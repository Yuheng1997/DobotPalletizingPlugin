-- Request a progress reset on the next remote palletizing start.
-- Only write 1; the palletizing script clears the coil after resetting.
local RESET_DI = 20       -- Set to the actual reset button DI, active high.
local RESET_COIL = 4090   -- Must match RemoteResetCoilID in the palletizing script.
local POLL_MS = 50
local CHECK_MS = 1000     -- Idle connection check interval.
local RETRY_MS = 1000     -- Delay before reconnecting after a failure.

local modbusId = nil
local retryIn = 0
local checkIn = 0

local function disconnect()
    if modbusId ~= nil then
        pcall(ModbusClose, modbusId)
    end
    modbusId = nil
    retryIn = RETRY_MS
    print("Reset background: communication failed, reconnecting")
end

local function readCoil()
    local ok, value = pcall(GetCoils, modbusId, RESET_COIL, 1)
    if ok and type(value) == "table" and (value[1] == 0 or value[1] == 1) then
        return value[1]
    end
    return nil
end

-- A button held at startup must be released and pressed again.
local lastPressed = DI(RESET_DI) == 1
local request = false

while true do
    local pressed = DI(RESET_DI) == 1
    if pressed and not lastPressed then
        request = true
    end
    lastPressed = pressed

    -- Keep sampling the button while waiting to reconnect.
    if modbusId == nil and retryIn <= 0 then
        local ok, err, id = pcall(ModbusCreate, "127.0.0.1", 502)
        if ok and err == 0 and id ~= nil then
            modbusId = id
            checkIn = 0
            print("Reset background: Modbus connected")
        else
            retryIn = RETRY_MS
            print("Reset background: connection failed, retrying")
        end
    end

    if modbusId ~= nil and (request or checkIn <= 0) then
        local value = readCoil()
        checkIn = CHECK_MS
        if value == nil then
            disconnect()
        elseif request and value == 1 then
            request = false -- Merge repeated button presses into the pending request.
        elseif request then
            -- Some controllers return no status from SetCoils; verify by reading back.
            local ok, err = pcall(SetCoils, modbusId, RESET_COIL, 1, {1})
            if ok and (err == nil or err == 0) and readCoil() == 1 then
                request = false
                print("Reset background: reset requested on coil 4090")
            else
                disconnect()
            end
        end
        -- Retain an unconfirmed request across communication failures.
    end

    Wait(POLL_MS)
    retryIn = retryIn - POLL_MS
    checkIn = checkIn - POLL_MS
end
