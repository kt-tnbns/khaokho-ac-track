-- KK Cinema: plays camera shots from shots.json. Controlled through control.txt:
--   hold <shot>            hold first frame of shot (1-based)
--   still <shot> <t>       freeze at time t (s) of shot
--   play <from> <to>       play shots from..to, then write done.txt
local dir = ac.getFolder(ac.FolderID.ACApps) .. '/lua/kk_cinema/'
local data = nil
local cam = nil
local mode, shotA, shotB, tShot = 'idle', 1, 1, 0
local lastCtl, ctlTimer = '', 0
local status = ''
local rframe, rfps, rtotal, rstart = 0, 30, 0, {}
ac.onScreenshot(function ()
  if false then
    rframe = rframe + 1
    io.save(dir .. 'frame.txt', tostring(rframe))
    if rframe >= rtotal then mode = 'idle'; io.save(dir .. 'done.txt', 'done'); log('render done ' .. rframe) end
  end
end)

local function log(s)
  status = status .. s .. '\n'
  io.save(dir .. 'status.txt', status)
end

local function loadShots()
  local raw = io.load(dir .. 'shots.json')
  if raw then data = JSON.parse(raw); log('shots ' .. #data.shots) else log('no shots.json') end
end

local function sample(shot, t)
  local keys = shot.keys
  local hz = data.hz
  local f = math.max(0, t * hz)
  local i = math.floor(f)
  if i >= #keys - 1 then local k = keys[#keys]; return k, k, 0 end
  return keys[i + 1], keys[i + 2], f - i
end

local function apply(shot, t)
  local a, b, u = sample(shot, t)
  local p = vec3(a[1] + (b[1] - a[1]) * u, a[2] + (b[2] - a[2]) * u, a[3] + (b[3] - a[3]) * u)
  local l = vec3(a[4] + (b[4] - a[4]) * u, a[5] + (b[5] - a[5]) * u, a[6] + (b[6] - a[6]) * u):normalize()
  cam.transform.position:set(p)
  cam.transform.look:set(l)
  cam.transform.up:set(0, 1, 0)
  cam.fov = a[7] + (b[7] - a[7]) * u
  cam.dofFactor = 0
  cam.ownShare = 1
end

local function readControl()
  local c = io.load(dir .. 'control.txt') or ''
  if c ~= lastCtl then
    lastCtl = c
    local w = {}
    for x in c:gmatch('%S+') do w[#w + 1] = x end
    if w[1] == 'reload' then loadShots()
    elseif w[1] == 'hold' then mode = 'hold'; shotA = tonumber(w[2]) or 1; tShot = 0
    elseif w[1] == 'still' then mode = 'hold'; shotA = tonumber(w[2]) or 1; tShot = tonumber(w[3]) or 0
    elseif w[1] == 'rframe' then
      if mode ~= 'render' or shotA ~= tonumber(w[2]) then
        shotA = tonumber(w[2]) or 1; shotB = tonumber(w[3]) or #data.shots; rfps = tonumber(w[4]) or 30
        rtotal = 0; rstart = {}
        for i = shotA, shotB do rstart[#rstart + 1] = rtotal; rtotal = rtotal + math.floor(data.shots[i].dur * rfps) end
        pcall(function() ac.setWeatherTimeMultiplier(0) end)
        io.save(dir .. 'total.txt', tostring(rtotal))
      end
      mode = 'render'; rframe = tonumber(w[5]) or 0
      io.save(dir .. 'frame.txt', tostring(rframe))
    elseif w[1] == 'render' then
      shotA = tonumber(w[2]) or 1; shotB = tonumber(w[3]) or #data.shots; rfps = tonumber(w[4]) or 30
      rframe = 0; rtotal = 0; rstart = {}
      for i = shotA, shotB do rstart[#rstart + 1] = rtotal; rtotal = rtotal + math.floor(data.shots[i].dur * rfps) end
      mode = 'render'; io.save(dir .. 'frame.txt', '0'); io.save(dir .. 'done.txt', '')
      pcall(function() ac.setWeatherTimeMultiplier(0) end)
      log('render total ' .. rtotal)
    elseif w[1] == 'play' then mode = 'play'; shotA = tonumber(w[2]) or 1; shotB = tonumber(w[3]) or #data.shots; tShot = 0
      io.save(dir .. 'done.txt', '')
    end
    log('ctl ' .. c)
  end
end

function script.update(dt)
  if not data then loadShots() end
  ctlTimer = ctlTimer + dt
  if ctlTimer > 0.2 then ctlTimer = 0; readControl() end
  if (mode == 'idle' and not cam) or not data then return end
  if mode == 'idle' then return end
  if ac.getSim().isPaused then pcall(function() ac.tryToPause(false) end) end
  if not cam then
    cam = ac.grabCamera('kk cinema')
    if not cam then return end
    pcall(function() ac.setCarActive(0, false) end)
    pcall(function() ac.setAppsHidden(true) end)
    pcall(function() log('start ' .. tostring(ac.trySimKeyPressCommand('__CM_START_SESSION'))) end)
    pcall(function() ac.setAudioVolume('main', 0) end)
    log('camera grabbed')
  end
  if mode == 'render' then
    local f = math.min(rframe, rtotal - 1)
    local k = #rstart
    while k > 1 and rstart[k] > f do k = k - 1 end
    local sh = data.shots[shotA + k - 1]
    apply(sh, (f - rstart[k]) / rfps)
    return
  end
  if ac.getSim().isPaused then pcall(function() ac.tryToPause(false) end) end
  local shot = data.shots[shotA]
  if mode == 'play' then
    tShot = tShot + dt
    if tShot > shot.dur then
      if shotA < shotB then shotA = shotA + 1; tShot = tShot - shot.dur; shot = data.shots[shotA]
      else mode = 'hold'; tShot = shot.dur; io.save(dir .. 'done.txt', 'done'); log('done') end
    end
  end
  apply(shot, math.min(tShot, shot.dur))
end
