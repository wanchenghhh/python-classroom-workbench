"""Trusted guest code executed by the provisioned CPython WASI interpreter."""

HARNESS = r'''
import sys

allowed = {name: getattr(__import__("builtins"), name) for name in
           ("list", "set", "dict", "tuple", "len", "range", "enumerate", "sorted", "reversed", "zip", "sum", "min", "max")}
compiled = compile(sys.argv[1], "<exercise>", "exec")
def load(value):
    return int(value[1:]) if value[0] == "i" else value[1:]

def valid(value):
    return type(value) is int and -1000000 <= value <= 1000000 or (
        type(value) is str and 0 < len(value) <= 24 and value.isascii() and value.isalnum())

def encode(value):
    return ("i" if type(value) is int else "s") + str(value)

for case in sys.argv[2].split("|"):
    input_list = [load(value) for value in case.split(",")] if case else []
    namespace = {"__builtins__": allowed}
    try:
        exec(compiled, namespace)
        result = namespace["dedupe"](input_list[:])
        if type(result) is not list or len(result) > 30 or not all(valid(value) for value in result):
            print("E invalid_return")
        else:
            print("A " + ",".join(encode(value) for value in result))
    except MemoryError:
        print("E memory")
        break
    except Exception:
        print("E runtime")
'''
