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
        values={39:b'\x00',0:b'\x00',27:b'\x03'}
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
    assert body['success'] and len(body['data'])==10
    assert body['data']['product_number']['value']==1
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
