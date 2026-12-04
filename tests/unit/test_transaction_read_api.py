from contextlib import contextmanager
from types import SimpleNamespace
import struct

import pytest
from fastapi.responses import JSONResponse

from api.app import create_app
from api.config import ApiSettings
from services.transaction_service import TransactionService


def record_payload():
    data=bytearray(0x2F); data[0]=0
    data[1:5]=struct.pack('>f',12.5); data[5:9]=(123).to_bytes(4,'big')
    data[9:13]=struct.pack('>i',456); data[13:17]=struct.pack('>i',12345)
    data[17:21]=struct.pack('>i',12000); data[25]=2
    data[29:47]=b'26-11-17 12:00:00\0'
    return bytes(data)


class LCPStub:
    is_connected=True; latest_exchange=None
    def __init__(self,payload): self.payload=payload; self.requests=[]
    def send_command(self,request):
        self.requests.append(request); return SimpleNamespace(payload=self.payload)


class RuntimeStub:
    def __init__(self,enabled,payload=None,fail=False):
        self.settings=ApiSettings(enable_transaction_record_read=enabled)
        self.opened=self.closed=0; self.client=LCPStub(payload or record_payload()); self.fail=fail
        self.services=SimpleNamespace(transactions=TransactionService(self.client))
    @contextmanager
    def device_session(self):
        self.opened+=1
        try:
            if self.fail: raise OSError('mock TCP failure')
            yield self.services
        finally: self.closed+=1
    def startup(self): pass
    def shutdown(self): pass

def api_call(runtime):
    app=create_app(runtime,runtime.settings)
    route=next(r for mounted in app.routes for r in getattr(getattr(mounted,'original_router',None),'routes',[mounted]) if getattr(r,'path',None)=='/api/v1/transactions/oldest')
    return route.endpoint()


def test_config_defaults_transaction_read_disabled():
    assert ApiSettings().enable_transaction_record_read is False


def test_disabled_api_does_not_open_session_or_send_command():
    rt=RuntimeStub(False); response=api_call(rt)
    assert isinstance(response,JSONResponse) and response.status_code==503
    assert b'TRANSACTION_READ_DISABLED' in response.body
    assert b'"session_closed":true' in response.body
    assert rt.opened==rt.closed==0 and rt.client.requests==[]


def test_enabled_api_sends_one_2a_parses_and_closes_without_delete():
    rt=RuntimeStub(True); body=api_call(rt)
    assert body['success'] is True
    assert body['data']['sale_number']==456 and body['data']['date_time']=='26-11-17 12:00:00'
    assert body['meta']['session_closed'] is True
    assert rt.client.requests==[b'\x2a'] and rt.opened==rt.closed==1


@pytest.mark.parametrize('rc',[125,67])
def test_nonzero_rc_preserved_unknown_and_single_request(rc):
    rt=RuntimeStub(True,bytes([rc])); body=api_call(rt)
    assert body['meta']['return_code']==rc
    assert body['meta']['return_code_status']=='UNKNOWN / UNVERIFIED_DEVICE_RESPONSE_CODE'
    assert body['data'] is None and rt.client.requests==[b'\x2a']


def test_truncated_record_returns_validation_error_and_closes():
    rt=RuntimeStub(True,record_payload()[:-1])
    with pytest.raises(Exception): api_call(rt)
    assert rt.client.requests==[b'\x2a'] and rt.opened==rt.closed==1


def test_tcp_error_closes_context_without_command():
    rt=RuntimeStub(True,fail=True)
    with pytest.raises(OSError): api_call(rt)
    assert rt.opened==rt.closed==1 and rt.client.requests==[]
