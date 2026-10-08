from contextlib import contextmanager
from types import SimpleNamespace

import pytest

from slave_bot import db, executor, state


@pytest.mark.parametrize("held,qty,halted,conflict,expected", [
    (-200,200,False,False,db.STATUS_SUBMITTED),
    (-200,201,False,False,db.STATUS_BLOCKED),
    (-200,100,False,False,db.STATUS_BLOCKED),
    (0,200,False,False,db.STATUS_BLOCKED),
    (200,200,False,False,db.STATUS_BLOCKED),
    (-200,200,True,False,db.STATUS_BLOCKED),
    (-200,200,False,True,db.STATUS_BLOCKED),
])
def test_guarded_cover(tmp_path,monkeypatch,held,qty,halted,conflict,expected):
    conn=db.connect(tmp_path/'slave.sqlite'); db.init(conn)
    current=state.State(); current.halted=halted
    submitted=[]
    class Broker:
        def get_account(self): return {'equity':'7600','buying_power':'0','maintenance_margin':'48000'}
        def get_clock(self): return {'is_open':True}
        def get_positions(self): return [{'symbol':'SPY','qty':str(held),'asset_class':'us_equity'}]
        def list_orders(self,**kwargs): return [{'symbol':'SPY'}] if conflict else []
        def submit_market_order(self,**kwargs):
            submitted.append(kwargs)
            return executor.broker.OrderResult(broker_order_id='cover-1',status='new',symbol='SPY',side='buy',qty=qty,raw={})
        def close(self): pass
    @contextmanager
    def transaction(): yield current
    monkeypatch.setattr(executor.config,'load_alpaca_config',lambda:SimpleNamespace(is_live=False))
    monkeypatch.setattr(executor.broker,'create_trading_broker',lambda cfg:Broker())
    monkeypatch.setattr(executor.state,'load',lambda:current)
    monkeypatch.setattr(executor.state,'transaction',transaction)
    req=db.create_stock_market_buy(conn,symbol='SPY',qty=qty,payload={
        'recovery_action':'cover_residual_stock','instruction_id':'RECOVERY_SPY_2026-10-08_cover200'})
    result=executor.execute_request(conn,req)
    assert result.status==expected
    assert bool(submitted)==(expected==db.STATUS_SUBMITTED)
    conn.close()
