"""Native editor invocations shared by the update runner and its discovery runbook."""


def editor_arguments(engine, project, script):
    if engine == "blender":
        return ["-b", "--factory-startup", "--python-exit-code", "1", "--python", str(script)]
    return [str(project), f"-ExecutePythonScript={script}", "-unattended", "-nop4", "-nosplash",
            "-EnablePlugins=PythonScriptPlugin,EditorScriptingUtilities,GeometryScripting,EditorToolset,PhysicsToolsets",
            "-DDC-ForceMemoryCache", "-RenderOffScreen", "-stdout", "-FullStdOutLogOutput"]


def headless_runbook():
    from greenware.matrix.run import TIMEOUTS

    return {engine: {"arguments": editor_arguments(engine, "<copied.uproject>", "<update_placed.py>"),
                     "timeout_seconds_per_process": TIMEOUTS[engine]}
            for engine in ("blender", "unreal")}
