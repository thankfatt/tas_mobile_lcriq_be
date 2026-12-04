import socket
import threading
import time
from queue import Queue, Empty

import pytest

from lcp.client import LCPClient
from lcp.exceptions import (
    CommandOutcomeUnknownError,
    DeviceBusyError,
    LCPConnectionError,
    PendingRequestError,
)
from lcp.protocol import build_lcp_message
from lcp.stream_parser import LCPStreamParser


def make_client_and_device():
    class MemorySocket:
        def __init__(self):
            self.incoming=Queue(); self.peer=None; self.timeout=None; self.closed=False
        def sendall(self,data): self.peer.incoming.put(bytes(data))
        def recv(self,size):
            try: item=self.incoming.get(timeout=self.timeout)
            except Empty: raise socket.timeout("timed out")
            if item is None: return b""
            return item[:size]
        def settimeout(self,value): self.timeout=value
        def shutdown(self,how): self.close()
        def close(self):
            if not self.closed:
                self.closed=True; self.incoming.put(None)
                if self.peer and not self.peer.closed: self.peer.incoming.put(None)
    client_sock, device_sock = MemorySocket(), MemorySocket()
    client_sock.peer=device_sock; device_sock.peer=client_sock
    client = LCPClient("fake-device", 10000, to_node=250, from_node=254)
    client._socket = client_sock
    return client, device_sock


def read_one_frame(sock):
    parser = LCPStreamParser()
    while True:
        chunk = sock.recv(4096)
        if not chunk:
            raise RuntimeError("client socket closed")
        frames = parser.feed(chunk)
        if frames:
            return frames[0]


def send_response(sock, request_frame, data=b"\x00\x00", status_flags=0):
    response_status = 0x80 | request_frame.status.message_id | status_flags
    response = build_lcp_message(
        to_node=254,
        from_node=250,
        status=response_status,
        data=data,
    )
    sock.sendall(response)


def test_client_synchronizes_then_sends_command_with_toggled_identifier():
    client, device_sock = make_client_and_device()

    def fake_device():
        sync_request = read_one_frame(device_sock)
        assert sync_request.status.synchronization
        send_response(device_sock, sync_request)

        normal_request = read_one_frame(device_sock)
        assert not normal_request.status.synchronization
        assert normal_request.status.message_id == 1
        assert normal_request.data == b"\x28"
        send_response(device_sock, normal_request, b"\x00\x00\x00\x00\x00\x00")

    thread = threading.Thread(target=fake_device, daemon=True)
    thread.start()

    sync_response = client.synchronize()
    normal_response = client.send_command(b"\x28")

    assert sync_response.payload == b"\x00\x00"
    assert normal_response.payload == b"\x00\x00\x00\x00\x00\x00"

    client.disconnect()
    device_sock.close()
    thread.join(timeout=1)


def test_client_handles_response_split_across_tcp_reads():
    client, device_sock = make_client_and_device()

    def fake_device():
        request = read_one_frame(device_sock)
        response = build_lcp_message(254, 250, 0x80, b"\x00\x00")
        device_sock.sendall(response[:3])
        time.sleep(0.02)
        device_sock.sendall(response[3:])

    thread = threading.Thread(target=fake_device, daemon=True)
    thread.start()

    response = client.synchronize()
    assert response.payload == b"\x00\x00"

    client.disconnect()
    device_sock.close()
    thread.join(timeout=1)


def test_client_raises_busy_without_retrying_command():
    client, device_sock = make_client_and_device()

    def fake_device():
        request = read_one_frame(device_sock)
        send_response(device_sock, request)
        request = read_one_frame(device_sock)
        send_response(device_sock, request, status_flags=0x04)

    thread = threading.Thread(target=fake_device, daemon=True)
    thread.start()

    client.synchronize()
    with pytest.raises(DeviceBusyError):
        client.send_command(b"\x24\x00")

    assert client.is_connected
    client.disconnect()
    device_sock.close()
    thread.join(timeout=1)


def test_client_requires_synchronization_before_regular_command():
    client, device_sock = make_client_and_device()

    with pytest.raises(LCPConnectionError):
        client.send_command(b"\x28")

    client.disconnect()
    device_sock.close()


def test_client_timeout_after_send_is_unknown_and_socket_is_closed():
    client, device_sock = make_client_and_device()
    client.read_timeout = 0.05
    client._socket.settimeout(0.05)

    def fake_device():
        read_one_frame(device_sock)
        # Không gửi response: thiết bị có thể đã nhận request nhưng im lặng.
        time.sleep(0.1)

    thread = threading.Thread(target=fake_device, daemon=True)
    thread.start()

    with pytest.raises(CommandOutcomeUnknownError):
        client.synchronize()

    assert not client.is_connected
    device_sock.close()
    thread.join(timeout=1)


def test_pending_delayed_request_must_be_checked_before_new_command():
    client, device_sock = make_client_and_device()

    def fake_device():
        sync_request = read_one_frame(device_sock)
        send_response(device_sock, sync_request)
        delayed_request = read_one_frame(device_sock)
        send_response(device_sock, delayed_request, status_flags=0x04)
        check_request = read_one_frame(device_sock)
        assert check_request.data == b"\x7D"
        send_response(device_sock, check_request, data=b"\x00\x00\x00")

    thread = threading.Thread(target=fake_device, daemon=True)
    thread.start()

    client.synchronize()
    with pytest.raises(DeviceBusyError):
        client.send_command(b"\x24\x00")

    with pytest.raises(PendingRequestError):
        client.send_command(b"\x28")

    response = client.check_delayed_request()
    assert response.payload == b"\x00\x00\x00"
    # Khi check request hoàn tất, một command tiếp theo mới được phép chạy.
    client.disconnect()
    device_sock.close()
    thread.join(timeout=1)


def test_abort_delayed_request_uses_documented_message_id_0x7e():
    client, device_sock = make_client_and_device()

    def fake_device():
        sync_request = read_one_frame(device_sock)
        send_response(device_sock, sync_request)
        delayed_request = read_one_frame(device_sock)
        send_response(device_sock, delayed_request, status_flags=0x04)
        abort_request = read_one_frame(device_sock)
        assert abort_request.data == b"\x7E"
        send_response(device_sock, abort_request, data=b"\x00")

    thread = threading.Thread(target=fake_device, daemon=True)
    thread.start()

    client.synchronize()
    with pytest.raises(DeviceBusyError):
        client.send_command(b"\x24\x00")
    response = client.abort_delayed_request()
    assert response.payload == b"\x00"

    client.disconnect()
    device_sock.close()
    thread.join(timeout=1)


def test_client_rejects_response_with_wrong_node_addresses():
    client, device_sock = make_client_and_device()

    def fake_device():
        sync_request = read_one_frame(device_sock)
        send_response(device_sock, sync_request)
        request = read_one_frame(device_sock)
        bad_response = build_lcp_message(
            to_node=253,  # Client mong đợi response gửi về node 254.
            from_node=250,
            status=0x81,
            data=b"\x00",
        )
        device_sock.sendall(bad_response)

    thread = threading.Thread(target=fake_device, daemon=True)
    thread.start()
    client.synchronize()

    with pytest.raises(CommandOutcomeUnknownError) as error:
        client.send_command(b"\x28")

    assert "Sai địa chỉ response" in str(error.value.__cause__)
    assert not client.is_connected
    device_sock.close()
    thread.join(timeout=1)


def test_client_rejects_frame_that_is_not_marked_as_response():
    client, device_sock = make_client_and_device()

    def fake_device():
        sync_request = read_one_frame(device_sock)
        send_response(device_sock, sync_request)
        read_one_frame(device_sock)
        bad_response = build_lcp_message(
            to_node=254,
            from_node=250,
            status=0x01,  # Bit 7 bằng 0 nên đây là command, không phải response.
            data=b"\x00",
        )
        device_sock.sendall(bad_response)

    thread = threading.Thread(target=fake_device, daemon=True)
    thread.start()
    client.synchronize()

    with pytest.raises(CommandOutcomeUnknownError) as error:
        client.send_command(b"\x28")

    assert "Status bit 7" in str(error.value.__cause__)
    assert not client.is_connected
    device_sock.close()
    thread.join(timeout=1)


def test_client_rejects_response_with_wrong_message_identifier():
    client, device_sock = make_client_and_device()

    def fake_device():
        sync_request = read_one_frame(device_sock)
        send_response(device_sock, sync_request)
        read_one_frame(device_sock)
        bad_response = build_lcp_message(
            to_node=254,
            from_node=250,
            status=0x80,  # Client chờ identifier=1.
            data=b"\x00",
        )
        device_sock.sendall(bad_response)

    thread = threading.Thread(target=fake_device, daemon=True)
    thread.start()
    client.synchronize()

    with pytest.raises(CommandOutcomeUnknownError) as error:
        client.send_command(b"\x28")

    assert "Message Identifier không khớp" in str(error.value.__cause__)
    assert not client.is_connected
    device_sock.close()
    thread.join(timeout=1)
