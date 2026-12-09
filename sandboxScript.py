'''luaExec
sim = require'sim-2'
local info = sim.app.customData.pythonSandboxRestartInfo
if (not info) or (info.session ~= sim.app.sessionId) then
    info = {session = sim.app.sessionId, last = -20.0}
    sim.app.customData.pythonSandboxRestartInfo = info
end

sim.self.restartOnError = (sim.app.systemTime > info.last + 5.0)

if sim.self.restartOnError then
    info.last = sim.app.systemTime
    sim.app.customData.pythonSandboxRestartInfo = info
else
    sim.app:logWarn("Too many restarts detected, script's restartOnError is now turned off")
end
'''

import sim

def sysCall_init():
    sim.app.logInfo("Python sandbox initialized")

    global app, scene, self
    app, scene, self = sim.app, sim.scene, sim.self
