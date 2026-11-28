import ast
import hashlib
from pathlib import Path
from threading import Lock, Timer

from app.errors import AppError
from app.exercise_samples import WORD_SAMPLES, expected_output
from app.schemas import GradeFeedback
from app.wasm_harness import HARNESS

WASM_DIGEST = "5ca87ae359197bc5af5dc2fb934e3267eeb569356875aa8621c1792b59f22640"

ALLOWED_NAMES = {
    "list", "set", "dict", "tuple", "len", "range", "enumerate", "sorted", "reversed", "zip", "sum", "min", "max",
}
ALLOWED_ATTRIBUTES = {"append", "add", "fromkeys", "extend"}
ALLOWED_NODES = (
    ast.Module, ast.FunctionDef, ast.arguments, ast.arg, ast.Name, ast.Load, ast.Store,
    ast.Expr, ast.Return, ast.Assign, ast.AugAssign, ast.For, ast.While, ast.If, ast.IfExp,
    ast.Break, ast.Continue, ast.Pass, ast.List, ast.Set, ast.Dict, ast.Tuple, ast.Subscript,
    ast.Slice, ast.Constant, ast.Attribute, ast.Call, ast.Compare, ast.BoolOp, ast.BinOp, ast.UnaryOp,
    ast.ListComp, ast.SetComp, ast.DictComp, ast.comprehension,
    ast.In, ast.NotIn, ast.Eq, ast.NotEq, ast.Lt, ast.LtE, ast.Gt, ast.GtE, ast.Is, ast.IsNot,
    ast.And, ast.Or, ast.Not, ast.Add, ast.Sub, ast.Mult, ast.Mod, ast.FloorDiv, ast.USub, ast.UAdd,
)


def validate_code(code: str):
    try:
        tree = ast.parse(code)
    except (SyntaxError, ValueError, RecursionError):
        raise AppError(422, "unsupported_code") from None
    if len(tree.body) != 1 or not isinstance(tree.body[0], ast.FunctionDef):
        raise AppError(422, "unsupported_code")
    fn = tree.body[0]
    arguments = fn.args
    if (fn.name != "dedupe" or fn.decorator_list or fn.returns or fn.type_params
            or arguments.posonlyargs or arguments.vararg or arguments.kwarg
            or arguments.kwonlyargs or arguments.defaults or len(arguments.args) != 1
            or arguments.args[0].annotation):
        raise AppError(422, "unsupported_code")
    for index, node in enumerate(ast.walk(tree)):
        if index >= 400 or not isinstance(node, ALLOWED_NODES):
            raise AppError(422, "unsupported_code")
        if (isinstance(node, ast.FunctionDef) and node is not fn
                or isinstance(node, (ast.Name, ast.arg)) and "__" in (node.id if isinstance(node, ast.Name) else node.arg)
                or isinstance(node, ast.Attribute) and node.attr not in ALLOWED_ATTRIBUTES):
            raise AppError(422, "unsupported_code")
        if isinstance(node, ast.Call):
            target = node.func
            if not (isinstance(target, ast.Name) and target.id in ALLOWED_NAMES
                    or isinstance(target, ast.Attribute) and target.attr in ALLOWED_ATTRIBUTES):
                raise AppError(422, "unsupported_code")
        if isinstance(node, ast.Constant) and type(node.value) not in (int, bool, str, type(None)):
            raise AppError(422, "unsupported_code")


class Evaluator:
    def __init__(self, root: Path):
        self.root = root
        self.lock = Lock()
        self.runtime = None

    @property
    def ready(self) -> bool:
        return (self.root / "python.wasm").is_file() and (self.root / "lib" / "python3.12").is_dir()

    def _load(self):
        import wasmtime

        config = wasmtime.Config()
        config.consume_fuel = True
        config.epoch_interruption = True
        engine = wasmtime.Engine(config)
        code = (self.root / "python.wasm").read_bytes()
        if hashlib.sha256(code).hexdigest() != WASM_DIGEST:
            raise AppError(503, "sandbox_unavailable")
        try:
            module = wasmtime.Module(engine, code)
        except wasmtime.WasmtimeError:
            raise AppError(503, "sandbox_unavailable") from None
        self.runtime = (engine, module)
        return self.runtime

    def execute(self, script: str, *arguments: str) -> bytes:
        if not self.ready:
            raise AppError(503, "sandbox_unavailable")
        if not self.lock.acquire(blocking=False):
            raise AppError(503, "evaluation_busy")
        try:
            import wasmtime

            engine, module = self.runtime or self._load()
            store = wasmtime.Store(engine)
            store.set_limits(memory_size=64 * 1024 * 1024, instances=1, memories=1)
            store.set_fuel(500_000_000)
            store.set_epoch_deadline(1)
            output = bytearray()
            discarded = 0
            overflow = False

            def stdout(data: bytes) -> int:
                nonlocal overflow
                if len(output) + len(data) > 4096:
                    overflow = True
                    return -1
                output.extend(data)
                return len(data)

            def stderr(data: bytes) -> int:
                nonlocal discarded
                discarded += len(data)
                return len(data) if discarded <= 4096 else -1

            wasi = wasmtime.WasiConfig()
            wasi.argv = ["python", "-I", "-B", "-c", script, *arguments]
            wasi.preopen_dir(str(self.root / "lib"), "/lib", fs_mutable=False)
            wasi.stdout_custom = stdout
            wasi.stderr_custom = stderr
            store.set_wasi(wasi)
            linker = wasmtime.Linker(engine)
            linker.define_wasi()
            timer = Timer(3.0, engine.increment_epoch)
            timer.daemon = True
            timer.start()
            try:
                instance = linker.instantiate(store, module)
                instance.exports(store)["_start"](store)
            except wasmtime.Trap as trap:
                if trap.trap_code in (wasmtime.TrapCode.OUT_OF_FUEL, wasmtime.TrapCode.INTERRUPT):
                    raise AppError(422, "evaluation_timeout") from None
                raise AppError(503, "sandbox_unavailable") from None
            except wasmtime.WasmtimeError:
                raise AppError(503, "sandbox_unavailable") from None
            finally:
                timer.cancel()
                timer.join()
            if overflow:
                raise AppError(503, "sandbox_unavailable")
            return bytes(output)
        except AppError:
            raise
        except (ImportError, OSError, ValueError, TypeError, RuntimeError):
            raise AppError(503, "sandbox_unavailable") from None
        finally:
            self.lock.release()

    def grade(self, code: str, sample: list[int | str]) -> tuple[bool, GradeFeedback]:
        validate_code(code)
        if isinstance(sample[0], str):
            inputs = [sample, WORD_SAMPLES[0], [], ["lime", "lime"], WORD_SAMPLES[1]]
        else:
            inputs = [sample, [3, 1, 3, 2, 1], [], [7, 7, 7], [0, -2, 0, 3, -2]]
        unique_inputs = [list(case) for case in dict.fromkeys(map(tuple, inputs))]
        inputs_arg = "|".join(",".join(("i" if type(value) is int else "s") + str(value) for value in case)
                              for case in unique_inputs)
        results = self.execute(HARNESS, code, inputs_arg).decode("ascii").splitlines()
        for index, (case, result) in enumerate(zip(unique_inputs, results)):
            expected = expected_output(case)
            label, _, value = result.partition(" ")
            if label not in ("A", "E"):
                raise AppError(503, "sandbox_unavailable")
            try:
                actual = ([
                    int(item[1:]) if item.startswith("i") else item[1:]
                    for item in value.split(",") if item
                ] if label == "A" else None)
            except ValueError:
                raise AppError(503, "sandbox_unavailable") from None
            if actual != expected:
                message = {
                    "invalid_return": "函数应返回由输入元素组成的列表。",
                    "memory": "运行超过评测内存上限。",
                    "runtime": "这组输入执行出错，请检查函数。",
                }.get(value if label == "E" else "", "这组输入的输出顺序或内容有差异。")
                return False, GradeFeedback(message=message, inputs=case, actual=actual,
                                            expected=expected, passed=index, total=len(unique_inputs))
        if len(results) != len(unique_inputs):
            raise AppError(503, "sandbox_unavailable")
        return True, GradeFeedback(message="全部固定用例通过。", passed=len(results), total=len(unique_inputs))
