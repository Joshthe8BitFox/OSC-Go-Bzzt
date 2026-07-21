import struct
import time
from types import SimpleNamespace

from pishock_studio.app import is_socket_or_touch_address
from pishock_studio.engine import MappingEngine
from pishock_studio.hub import HubManager
from pishock_studio.models import Mapping, Settings
from pishock_studio.osc import OSCListener, parse_packet


def osc_string(value: str) -> bytes:
    raw=value.encode()+b"\0"
    return raw+b"\0"*((-len(raw))%4)


def test_parse_float():
    packet=osc_string("/avatar/parameters/Touch")+osc_string(",f")+struct.pack(">f",0.5)
    address,value=next(parse_packet(packet))
    assert address=="/avatar/parameters/Touch"
    assert value==0.5


def test_disarmed_and_proximity_scaling():
    sent=[]
    settings=Settings(mappings=[Mapping(osc_address="/x",mode="proximity",intensity=80,cooldown=0)])
    engine=MappingEngine(settings,lambda *args: sent.append(args))
    engine.process("/x",1.0)
    assert sent==[]
    engine.armed=True; engine.process("/x",0.5)
    assert sent[0][2]==40


def test_pulse_only_rising_edge():
    sent=[]
    settings=Settings(mappings=[Mapping(osc_address="/x",mode="pulse",cooldown=0)])
    engine=MappingEngine(settings,lambda *args: sent.append(args)); engine.armed=True
    engine.process("/x",True); engine.process("/x",True); engine.process("/x",False); time.sleep(0.06); engine.process("/x",True)
    assert len(sent)==2


def test_binary_sends_on_and_off_only_on_state_changes():
    sent=[]
    settings=Settings(mappings=[Mapping(osc_address="/x",mode="binary")])
    engine=MappingEngine(settings,lambda *args: sent.append(args)); engine.armed=True
    engine.process("/x",True); engine.process("/x",True); engine.process("/x",False)
    assert len(sent)==2
    assert sent[0][2] > 0
    assert sent[1][2:] == (0, 0)


def test_proximity_sends_explicit_stop_at_minimum():
    sent=[]
    settings=Settings(mappings=[Mapping(osc_address="/x",mode="proximity",cooldown=0)])
    engine=MappingEngine(settings,lambda *args: sent.append(args)); engine.armed=True
    engine.process("/x",0.5); engine.process("/x",0.0)
    assert sent[-1][2:] == (0, 0)


def test_disabled_mapping_never_sends():
    sent=[]
    settings=Settings(mappings=[Mapping(osc_address="/x",mode="binary",enabled=False)])
    engine=MappingEngine(settings,lambda *args: sent.append(args)); engine.armed=True
    engine.process("/x",True)
    assert sent == []


def test_listener_never_uses_vrchat_output_port():
    listener=OSCListener("127.0.0.1",9001,lambda *_: None,lambda *_: None,"udp")
    assert not hasattr(listener,"port")


def test_hub_scan_rejects_unrelated_com_ports():
    headset=SimpleNamespace(vid=0x2833,pid=0x0186,description="VR headset",hwid="USB headset")
    hub=SimpleNamespace(vid=0x1A86,pid=0x7523,description="USB-SERIAL CH340",hwid="USB VID:PID=1A86:7523")
    assert HubManager.is_candidate_port(headset) is False
    assert HubManager.is_candidate_port(hub) is True


def test_mapping_address_filter_only_includes_socket_and_touch_parameters():
    assert is_socket_or_touch_address("/avatar/parameters/TouchZone")
    assert is_socket_or_touch_address("/avatar/parameters/SPSLL/Socket/Depth")
    assert is_socket_or_touch_address("/avatar/parameters/TPS_Internal/Orf/Front/Depth")
    assert not is_socket_or_touch_address("/avatar/parameters/AngularY")
    assert not is_socket_or_touch_address("/avatar/parameters/Physbone/Tail_Angle")
    assert not is_socket_or_touch_address("/avatar/change")
