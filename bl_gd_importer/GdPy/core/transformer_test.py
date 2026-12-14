from __future__ import annotations
from contextlib import contextmanager
from .transformer import *

# from __future__ import annotations
# from typing import Iterable, Generator, Any, Callable
# from inspect import isgenerator


def test_basic():
    class _transformer(Transformer):
        keep_steps = True
        def match(self, session, node):
            return True
        def transform(self, session, node:list)->Generator:
            node.append("PRE")

            res = yield STEP("A", "a", caching=False)
            node.append(res)

            res = yield STEP("B", "b", caching=False)
            node.append(res)

            res = yield STEP("C", "c", caching=True)
            node.append(res)

            return "D"

    session = Session([TransformerSet("", [_transformer])])
    node = []
    assert "a" == session.transform(node, step="A")
    assert "b" == session.transform(node, step="B")
    assert "c" == session.transform(node, step="C")
    assert "D" == session.transform(node)

    assert "c" == session.cache[id(node)].steps.get("C", None)
    assert None == session.cache[id(node)].steps.get("A", None)

    node == ["PRE", "A", "B", "C"]

def test_nested():
    lst = []

    class _Node():
        def __init__(self, name, children:Iterable[_Node]):
            self.name = name
            self.children = tuple(children)
    class _transformer(Transformer):
        def match(self, session, node):
            return True
        def transform(self, session, node:_Node)->Generator:
            children = yield TRANSFORM_CHILDREN(node.children)
            lst.append(node.name)
            return _Node(node.name+"_V2", children)

    session = Session([TransformerSet("", [_transformer])])

    root = _Node("A", [
        _Node("B",[]),
        _Node("C",[]),
        _Node("D",[
            _Node("E",[])
        ]),
    ])

    result = session.transform(root)

    assert result.name == "A_V2"
    assert not (result is root)
    assert len(result.children) == len(root.children) 
    assert result.children[0].name == "B_V2"

    assert lst == ["B","C","E","D","A"]

@contextmanager
def cvar_as(cvar:ContextVar, val:Any):
    t = cvar.set(val)
    yield
    cvar.reset(t)

def test_no_memoization_simple():
    ''' test disable caching depending on generator provider (transformer) flag'''
    cvar : ContextVar[bool] = ContextVar("", default=False) ## emulate mutable external changes

    class _transformer(Transformer):
        memoized = False
        def match(self, session, node):
            return True
        def transform(self, session, node:str)->Generator:
            if cvar.get():
                return node
            return None

    session = Session([TransformerSet("", [_transformer])], )

    with cvar_as(cvar, True):
        assert session.transform("string") == "string"

    with cvar_as(cvar, False):
        assert session.transform("string") is None

    with cvar_as(cvar, True):
        assert session.transform("string") == "string"




def test_context_simple():
    ''' Simple testing of context, without INTERUPT / STEP or other lateral movement
    Traverse and incriment contextual counter + 1 for depth, compare against manual tree
    NOTE: Context() is not a "translucent" stack, so for the current implimentation context *cannot* change between yield statments
        # Refs ofc remain, so some mutability between yields is possible  
    '''

    class _Node():
        def __init__(self, name, depth:int, children:Iterable[_Node]):
            self.name = name
            self.depth = depth
            self.children = tuple(children)
        def __repr__(self):
            return f"_Node({self.name}, {self.depth})"
    class _options(TransformerOptions):
        depth : ContextVar[int] = 0
        def __init__(self):
            self.depth = ContextVar("dept", default=0)
    count = ContextVar("", default=0)
    class _transformer(Transformer):
        def match(self, session, node):
            return True

        def transform(self, session, node:_Node)->Generator:

            assert node.depth == session.options["test"].depth.get()

            # yield LOG(LogMode.NOTE, note="Test")
            with cvar_as(session.options["test"].depth, node.depth + 1):
                res = yield TRANSFORM_CHILDREN(node.children)

            assert node.depth == session.options["test"].depth.get()
            
            session.c_run(count.set, session.c_run(count.get)+1)

            # if node.name == "F":
            #     raise Exception()

    session = Session([TransformerSet("", [_transformer], options={"test":_options})], )

    root = _Node("A", 0, [
        _Node("B", 1, []),
        _Node("C", 1, []),
        _Node("D", 1, [
            _Node("E", 2, [])
        ]),
        _Node("F", 1, []),
    ])

    result = session.transform(root)

    assert session.c_run(count.get) == 6

    # raise Exception(session.current_log_ptr.render(session))



# def test_log_tree_basic():
#     class _Node():
#         def __init__(self, flag_data:dict):
#             self.flag_data = flag_data
#     class _transformer():
#         def match(self, session, node):
#             return True
#         def transform(self, session, node:_Node)->Generator:
#             yield LOG(**node.flag_data)

#     trg = LogNode("T", {"Source":"A", "Target":"A1"})
#     src = _Node({"Source":"A", "Target":"A1"})

#     session = Session([TransformerSet("", [_transformer])], logging=True)
#     session.transform(src)

#     assert session.log_root.get() == trg


# def test_log_tree():
#     ''' This tests should be determining the order of operations that are reproduced by the log tree, 
#     and verify correct ordering of tree creation, and tree context. 
#     '''
#     class _Node():
#         def __repr__(self,):
#             return self.name
#         def __init__(self, name:str, target_name:str, children:Iterable=tuple(), steps:int=0, error=False):
#             self.name = name
#             self.children = children
#             self.target_name = target_name
#             self.steps = steps
#             self.error = error
#         def __hash__(self):
#             return hash(self.name)
#     class _transformer():
#         def match(self, session, node):
#             return True
#         def transform(self, session, node:_Node)->Generator:
#             ''' Iterate over instructions '''
#             for i in len(node.steps):
#                 yield STEP(str(i), None)
#             for c in node.children:
#                 yield TRANSFORM(c)
#             if node.error:
#                 raise NotImplementedError()
#             return node.target_name

#     trg = LogNode("T", {"Source":"A", "Target":"A1"}, [
#         LogNode("T", {"Source":"B", "Target":"B1"}, []),
#         LogNode("T", {"Source":"C", "Target":"...", "step":"1", "partial":True}, []),
#         LogNode("T", {"Source":"C", "Target":"C1"}, [
#             LogNode("T", {"Source":"E", "Target":"E1"}, []),
#         ]),
#         LogNode("T", {"Source":"C", "Target":"C1", "Cached":True}, []),
#         LogNode("T", {"Source":"F", "Target":"...", "Error":True, "Selected":True}, []), 
#     ])

#     src = _Node(name="A", target_name="A1", children=[
#         _Node(name="B", target_name="B1", children=[]),
#         _Node(name="C", target_name="C1", steps=1, children=[
#              _Node(name="E", target_name="E1", children=[]),
#         ]),
#         _Node(name="C", target_name="C1"), ## Should be retrieved fr hash
#         _Node(name="F", target_name="F1", error=True),
#     ])

#     session = Session([TransformerSet("", [_transformer])], logging=True)
    
#     try:
#         session.transform(src)
#     except:
#         pass
    
#     assert session.c_run(session.log_root.get) == trg
#     # assert session.log_root.get() == trg
