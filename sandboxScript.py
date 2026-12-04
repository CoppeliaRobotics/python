'''luaExec
sim = require'sim-2'
if (not sim.app.customData.pythonSandboxRestartInfo) or (sim.app.customData.pythonSandboxRestartInfo.session ~= sim.app.sessionId) then
    sim.app.customData.pythonSandboxRestartInfo = {session = sim.app.sessionId, last = -20.0}
else
    sim.app.customData.pythonSandboxRestartInfo = {session = sim.app.sessionId, last = sim.app.systemTime}
end
sim.self.restartOnError = (sim.app.systemTime > sim.app.customData.pythonSandboxRestartInfo.last + 5.0)
if not sim.self.restartOnError then
    sim.app:logWarn("Too many restarts detected, script's restartOnError is now turned off")
end
'''

import sim

def sysCall_init():
    sim.app.logInfo("Python sandbox initialized")

    global app, scene, self
    app, scene, self = sim.app, sim.scene, sim.self
