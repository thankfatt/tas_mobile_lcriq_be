from contextlib import contextmanager
from types import SimpleNamespace
import struct

import pytest
from api.app import create_app
from api.config import ApiSettings
from lcp.exceptions import LCPConnectionError
from services.models import FieldValue

class Device:
    def __init__(self, bad=None, transport=False): self.bad=bad; self.transport=transport
    def get_field(self,n):
        if n==self.bad:
            if self.transport: raise LCPConnectionError("mock transport")
            raise ValueError("mock field failure")
        values={39:b'\x00',0:b'\x00',27:b'\x03',94:b'\x03'}
        values.update({n:struct.pack('>i',n*100) for n in (2,3,5,6,13,14,17,18)})
        return FieldValue(n,values[n],0,0)

class Runtime:
    def __init__(self,bad=None,transport=False):
        self.settings=ApiSettings();self.open=0;self.closed=0;self.device=Device(bad,transport)
    @contextmanager
    def device_session(self):
        self.open+=1
        try: yield SimpleNamespace(device=self.device)
        finally: self.closed+=1
    def startup(self): pass
    def shutdown(self): pass

def route(app):
    return next(r for m in app.routes for r in getattr(getattr(m,'original_router',None),'routes',[m]) if getattr(r,'path',None)=='/api/v1/device/delivery-details')

def test_delivery_details_contract_and_session_cleanup():
    rt=Runtime(); body=route(create_app(rt,rt.settings)).endpoint()
    assert body['success'] and len(body['data'])==11
    assert body['data']['product_number']['value']==1
    assert body['data']['product_type']['value']=='Gasoline'
    assert body['data']['product_type']['rawValue']==3
    assert body['data']['preset_type']['value']=='Inventory'
    assert body['data']['gross_quantity']['value']=='2.00'
    assert body['meta']['session_closed'] and rt.open==rt.closed==1

@pytest.mark.parametrize(('field','expected'),[(0,16),(0, None),(27,'Required'),(27,None)])
def test_enum_decode(field,expected):
    from services.delivery_details_service import DeliveryDetailsService
    raw={0:b'\x0f',27:b'\x04'}[field] if expected is not None else {0:b'\x10',27:b'\xff'}[field]
    class D(Device):
        def get_field(self,n): return FieldValue(n,raw if n==field else super().get_field(n).raw,0,0)
    data=DeliveryDetailsService(D()).read()['fields']['product_number' if field==0 else 'preset_type']
    assert data['value']==expected

def test_transport_error_closes_session():
    rt=Runtime(2,True)
    with pytest.raises(LCPConnectionError): route(create_app(rt,rt.settings)).endpoint()
    assert rt.open==rt.closed==1


@pytest.mark.parametrize(('raw_value','expected'), [
    (0, 'Ammonia'), (1, 'Aviation Fuel'), (2, 'Distillate'), (3, 'Gasoline'),
    (4, 'Methanol'), (5, 'LPG'), (6, 'Lubricating Oil'), (7, 'No Product Type Associated'),
])
def test_product_type_list_2_mapping(raw_value, expected):
    from services.delivery_details_service import map_product_type
    decoded = map_product_type(raw_value)
    assert decoded == {'value': expected, 'displayValue': expected, 'rawValue': raw_value, 'status': 'OK'}


def test_unknown_product_type_preserves_code_and_uses_unknown_label():
    from services.delivery_details_service import map_product_type
    assert map_product_type(8) == {
        'value': None, 'displayValue': 'Unknown Product Type', 'rawValue': 8, 'status': 'UNKNOWN',
    }


def test_null_product_type_is_unavailable():
    from services.delivery_details_service import map_product_type
    assert map_product_type(None) == {
        'value': None, 'displayValue': None, 'rawValue': None, 'status': 'UNAVAILABLE',
    }


def test_product_number_is_not_used_to_infer_product_type():
    from services.delivery_details_service import DeliveryDetailsService
    result = DeliveryDetailsService(Device()).read()['fields']
    assert result['product_number']['value'] == 1
    assert result['product_type']['value'] == 'Gasoline'
    assert result['product_type']['rawValue'] == 3


def test_product_number_remains_available_when_product_type_response_is_missing():
    from services.delivery_details_service import DeliveryDetailsService

    class MissingProductTypeDevice(Device):
        def get_field(self, number):
            if number == 94:
                return FieldValue(number, b'', 0, 0)
            return super().get_field(number)

    result = DeliveryDetailsService(MissingProductTypeDevice()).read()['fields']
    assert result['product_number']['value'] == 1
    assert result['product_type']['value'] is None
    assert result['product_type']['rawValue'] is None
    assert result['product_type']['status'] == 'UNAVAILABLE'


def test_product_type_field_not_supported_by_device_is_distinguished():
    from services.delivery_details_service import DeliveryDetailsService
    from services.exceptions import DeviceCommandRejectedError

    class UnsupportedProductTypeDevice(Device):
        def get_field(self, number):
            if number == 94:
                raise DeviceCommandRejectedError(0x20, 33, 'invalid field')
            return super().get_field(number)

    result = DeliveryDetailsService(UnsupportedProductTypeDevice()).read()['fields']['product_type']
    assert result['status'] == 'UNSUPPORTED'
    assert result['value'] is None
    assert result['rawValue'] is None
