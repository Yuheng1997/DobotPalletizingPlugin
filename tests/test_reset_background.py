"""Mock the robot APIs to test reconnects without connecting to hardware."""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(os.environ.get('TEMP', '/tmp')) / 'codex-pallet-lua-test'))
from lupa import LuaRuntime

source = (Path(__file__).resolve().parents[1] / 'remote_reset_background.lua').read_text(encoding='utf-8-sig')
for scenario in ('healthy', 'connect_fail', 'idle_read_fail', 'write_fail', 'readback_fail', 'pending', 'held'):
    lua = LuaRuntime()
    lua.globals().scenario = scenario
    lua.execute('''
        tick, creates, closes, writes, reads = 0, 0, 0, 0, 0
        coil = scenario == 'pending' and 1 or 0
        function print() end
        function DI()
            if scenario == 'held' then return 1 end
            return tick == 2 and 1 or 0
        end
        function Wait(ms)
            assert(ms == 50)
            tick = tick + 1
            if tick >= 100 then error('TEST_DONE') end
        end
        function ModbusCreate()
            creates = creates + 1
            if scenario == 'connect_fail' and creates == 1 then return -1, nil end
            return 0, creates
        end
        function ModbusClose(id) closes = closes + 1 end
        function GetCoils(id, address, count)
            assert(address == 4090 and count == 1)
            reads = reads + 1
            if scenario == 'idle_read_fail' and reads == 1 then return nil end
            if scenario == 'readback_fail' and writes == 1 and not failed then
                failed = true
                error('read failure')
            end
            return {coil}
        end
        function SetCoils(id, address, count, values)
            assert(address == 4090 and count == 1 and values[1] == 1)
            writes = writes + 1
            if scenario == 'write_fail' and writes == 1 then return -1 end
            coil = 1
            -- Deliberately return nil, as allowed by the controller API.
        end
    ''')
    ok, message = lua.eval('function(s) return pcall(assert(load(s))) end')(source)
    assert not ok and 'TEST_DONE' in message, (scenario, message)
    g = lua.globals()
    assert g.reads >= 4, scenario  # Includes periodic idle health checks.
    if scenario == 'held':
        assert g.writes == 0 and g.coil == 0
    else:
        assert g.coil == 1, scenario
    if scenario in ('healthy', 'pending', 'held'):
        assert g.creates == 1 and g.closes == 0, scenario
    else:
        assert g.creates == 2, scenario
    if scenario in ('idle_read_fail', 'write_fail', 'readback_fail'):
        assert g.closes == 1, scenario
    if scenario in ('pending', 'held'):
        assert g.writes == 0, scenario
    elif scenario == 'write_fail':
        assert g.writes == 2
    else:
        assert g.writes == 1, scenario
print('PASS: connection reuse, idle checks, reconnects, retained requests, write/readback failures, pending requests, held button')
