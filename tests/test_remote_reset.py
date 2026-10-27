"""Run with Python + lupa; robot APIs are mocked, no robot connection is made."""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(os.environ.get('TEMP', '/tmp')) / 'codex-pallet-lua-test'))
from lupa import LuaRuntime

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / 'Palletizing_v2-5-0-stable/PalScript/Template/General'
SOURCE = (SCRIPTS / 'global.lua').read_text(encoding='utf-8-sig')


def runtime():
    lua = LuaRuntime()
    lua.execute('''
        package.preload.libplugin_eco = function() return {} end
        function RegistePauseHandler() end
        function RegisteContinueHandler() end
        function RegisteStopHandler() end
    ''')
    lua.execute(SOURCE)
    lua.execute('''
        regs, vals, outputs = {}, {}, {}
        coil, reads, acks, alarms = 1, 0, 0, 0
        function Wait() end
        function LogInfo() end
        function LogWarn() end
        function LogError() end
        function Alarm() alarms = alarms + 1; error('alarm') end
        function GetCoils(id, address, count)
            assert(address == 4090 and count == 1)
            reads = reads + 1
            if failRead then return nil end
            return {coil}
        end
        function SetCoils(id, address, count, values)
            assert(not Communication.Controller.Modbus.LinkState)
            assert(vals.PalletWorkingDataA and vals.PalletWorkingDataB)
            acks = acks + 1
            if not failAck then coil = values[1] end
        end
        function GetHoldRegs(id, address) return {regs[address]} end
        function SetHoldRegs(id, address, count, values)
            if address ~= failAddress then regs[address] = values[1] end
            return 0
        end
        function SetVal(key, value) vals[key] = DeepCopy(value) end
        function GetVal(key) return vals[key] end
        function SetOutputInt(key, value) outputs[key] = value end
        function GetBoxCnt(name, side)
            assert((side == Left and FirstPallet.StateValue.Enable == 1)
                or (side == Right and SecondPallet.StateValue.Enable == 1))
            return 10, 10
        end
        function GetLayerCnt(name, side) GetBoxCnt(name, side); return 2 end
        function GetOddBoxCnt(name, side, layer) GetBoxCnt(name, side); return 5, 0 end
        function DI() error('Unexpected sensor read') end
        function CheckDIRes() error('Unexpected sensor read') end
        RemoteMode = 1
        SimulateMode = 0
        AgingMode = 0
        FirstPallet.Mode, SecondPallet.Mode = WorkType.Pallet, WorkType.Pallet
        FirstPallet.State.Enable, SecondPallet.State.Enable = true, false
        MultPalletFunction = true -- deliberately stale
        Capacity.Num.Box, Capacity.Num.Pallet = 123, 12
        Time.Num.Hour, Capacity.TaskDone = 8, 1
        vals.PalletCapacity = {Box=123, Pallet=12}
        vals.PalletTime = {Hour=8}
        vals.PrevBoxCompleted = 42
        GetEnableStatus()
    ''')
    return lua


for path in SCRIPTS.glob('*.lua'):
    LuaRuntime().execute('assert(load(...))', path.read_text(encoding='utf-8-sig'))

for left, right in [(True, False), (False, True), (True, True)]:
    for depallet in [False, True]:
        lua = runtime()
        lua.globals().FirstPallet.State.Enable = left
        lua.globals().SecondPallet.State.Enable = right
        lua.execute('GetEnableStatus()')
        if depallet:
            lua.execute('FirstPallet.Mode = WorkType.Depallet; SecondPallet.Mode = WorkType.Depallet')
        lua.execute('''
            CheckRemoteResetRequest()
            assert(coil == 0 and acks == 1)
            assert(not Communication.Controller.Modbus.LinkState)
            for _, p in ipairs({FirstPallet, SecondPallet}) do
                local active = p.StateValue.Enable == 1
                local depal = p.Mode == WorkType.Depallet
                assert(p.PalletNum.LayerCount == (active and (depal and 2 or 1) or 0))
                assert(p.ProcessNum.BoxCount == (active and depal and 10 or 0))
                assert(p.LayerSheet.ReLSNum == (depal and 0 or p.ProcessNum.LayerSheetNum))
                assert(regs[p.RegisterID.ReLSNum] == p.LayerSheet.ReLSNum)
                assert(p.LayerSheet.Place == 0)
                if not active then GetPalletStatus(p) end
            end
            assert(vals.PalletPartPlaceA == 0 and vals.PalletPartPlaceB == 0)
            assert(Capacity.Num.Box == 123 and Capacity.Num.Pallet == 12)
            assert(Time.Num.Hour == 8 and Capacity.TaskDone == 1)
            assert(vals.PrevBoxCompleted == 42 and vals.PalletTime.Hour == 8)
            assert(regs[5012] == nil and regs[5013] == nil and regs[5044] == nil)
            local before = acks
            CheckRemoteResetRequest()
            assert(acks == before)
        ''')

for setup in ['RemoteMode = 0', 'coil = 0']:
    lua = runtime()
    lua.execute(setup + '; CheckRemoteResetRequest(); assert(acks == 0 and next(regs) == nil)')
    if 'RemoteMode' in setup:
        lua.execute('assert(reads == 0 and coil == 1)')

lua = runtime()
lua.execute('''
    WorkingMode = ModeType.Exh
    SecondPallet.State.Enable = true
    FirstPallet.Mode = WorkType.Depallet
    GetEnableStatus()
    CheckRemoteResetRequest()
    assert(regs[FirstPallet.RegisterID.PalletMode] == WorkType.Depallet)
    assert(vals.PalletModeA == WorkType.Depallet)
    assert(regs[FirstPallet.RegisterID.LastFinishDir] == 0)
    assert(regs[FirstPallet.RegisterID.PalletDir] == Left)
''')

for setup in ['failRead = true', 'failAddress = FirstPallet.RegisterID.Layer', 'failAck = true']:
    lua = runtime()
    lua.execute(setup)
    lua.execute('''
        local ok = pcall(CheckRemoteResetRequest)
        assert(not ok and coil == 1 and alarms == 1)
        assert(not Communication.Controller.Modbus.LinkState)
    ''')

lua = runtime()
lua.execute('''
    RemoteMode = 0
    regs[FirstPallet.RegisterID.PalletEnable] = 0
    regs[SecondPallet.RegisterID.PalletEnable] = 1
    GetEnableStatus()
    assert(FirstPallet.StateValue.Enable == 0 and SecondPallet.StateValue.Enable == 1)
''')

src0 = (SCRIPTS / 'src0.lua').read_text(encoding='utf-8')
startup = src0[src0.index('local function InitPallet()'):]
assert startup.index('InitModbus(true)') < startup.index('CheckRemoteResetRequest()')
assert startup.index('CheckRemoteResetRequest()') < startup.index('InitFSM()')
assert startup.index('InitFSM()') < startup.index('Modbus.LinkState = true')
print('PASS: Lua syntax, left/right/dual reset, pallet/depallet, preserved totals, normal/no-op startup, failures, sensor guards, startup order')
