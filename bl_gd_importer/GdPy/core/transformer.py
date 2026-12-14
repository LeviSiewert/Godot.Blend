from __future__ import annotations
from contextlib import contextmanager
from contextvars import ContextVar, copy_context
from typing import Iterable, Generator, Any, Callable
from inspect import isgeneratorfunction, isgenerator, isclass
from collections import namedtuple
from enum import Enum

@contextmanager
def cvar_as(cvar:ContextVar, val:Any):
    t = cvar.set(val)
    yield
    cvar.reset(t)

class Flag():
    def __init__(self,):
        pass
    def execute(self, session:Session, cid:int, settings:dict)->tuple[bool,Any,Any]:
        '''Returns: tuple[return:bool, return_val:Any|None, send_value:Any|None]  '''
        raise NotImplementedError()

class LogMode(Enum):
    ERROR = 0
    TRANSFORM = 1
    ROOT = 2
    NOTE = 3

log_renderer : ContextVar[Session] = ContextVar("log_renderer")

class LOG(Flag):
    ''' Both a flag && a tree component. Execute attaches self to session's tree pointer'''
    mode: LogMode
    kwargs: dict
    children : list[LOG]
    def __init__(self, mode:LogMode, **kwargs):
        self.mode = mode
        self.kwargs = kwargs
        self.children = []
    def execute(self, session:Session, cid:int, settings:dict)->tuple[bool,Any,Any]:
        session.c_run(session.log_pointer.get).children.append(self)
        ## if not retrieved via session.context, this would attach itself to the incorrect node in many circumstances
        return False, None, None
    
    def render(self, session:Session)->str:
        renderer = log_renderer.get()
        t = renderer.options["meta"].session.set(session)
        contents = log_renderer.get().transform(self)
        return "\n".join(contents)

    def __repr__(self):
        return "("+str(self.mode) + "[" + ",".join(["\n"+x.__repr__() for x in self.children]) +"])"

class STEP(Flag):
    def __init__(self, name:str, value:Any, caching:bool=False):
        self.name = name
        self.value = value
        self.caching = caching
    def execute(self, session:Session, cid:int, settings:dict)->tuple[bool,Any,Any]:
        if settings.get("step", None) == self.name:
            if self.caching:
                session.cache[cid].steps[self.name] = self.value
            del settings["step"]
            return True, self.value, self.value  
        
        return False, None, False

class TRANSFORM(Flag):
    def __init__(self, value:Any, **kwargs):
        self.value = value
        self.kwargs = kwargs
    def execute(self, session:Session, cid:int, settings:dict)->tuple[bool,Any,Any]:
        return False, None, session.transform(self.value, **self.kwargs)

class TRANSFORM_CHILDREN(Flag):
    def __init__(self, value:Any, as_generator:bool=False, **kwargs):
        self.value = value
        self.kwargs = kwargs
        self.as_generator = as_generator

    def execute(self, session:Session, cid:int, settings:dict)->tuple[bool,Any,Any]:
        gen = self.generator(session, settings)
        if self.as_generator:
            return False, None, gen
        return False, None, tuple(gen)
        
    def generator(self, session, settings):
        for x in self.value:
            yield session.transform(x, **self.kwargs)



class Transformer():
    memoized : bool = True
    keep_steps : bool = False 

    def match(self, session:Session, node:Any)->bool:
        raise NotImplementedError()

    def transform(self, session:Session, node:Any)->Generator[Any,Flag,Any]:
        raise NotImplementedError()
        yield

class TransformerSet():
    transformers : tuple[Transformer]
    def __init__(self, name:str, transformers:Iterable[Type[Transformer]|Transformer], options:dict={}):
        self.name = name 

        _transformers = []
        for x in transformers:
            if isclass(x):
                _transformers.append(x())
            else:
                _transformers.append(x)
        self.transformers = tuple(_transformers)
        
        self.options = {}
        for k,v in options.items():
            if isclass(v):
                self.options[k]=v()
            else:
                self.options[k]=v
        
    def match(self, session:Session, node:Node)->None|Transformer:
        for t in self.transformers:
            if t.match(session, node):
                return t
        return None

class TransformerOptions():
    ''' Generic container that stores context var settings & returns cache hash contribution '''
    
    def get_id_contributor(self, node:Any)->int:
        return 0

CacheEntry = namedtuple("CacheEntry", ["context", "transformer_cls", "transformer", "steps", "completed_result", "completed", "cid"])

class Session():    
    # flag_dump_cached_on_complete : bool = false

    cache : dict[int, CacheEntry]
    log_pointer : ContextVar[LOG]
    transformer_sets : ContextVar[Iterable[TransformerSet]] 
    _options : ContextVar[dict[str, Transformer_Options]]

    @property
    def options(self):
        return self.context.run(self._options.get)
    @options.setter
    def options(self, val):
        self.context.run(self._options.set, val)

    def c_run(self, func, *args, **kwargs):
        return self.context.run(func, *args, **kwargs)

    def __setup__(self):
        self._options = ContextVar("", default={})
        self.transformer_sets = ContextVar("", default=tuple())
        self.log_pointer = ContextVar("", default=None)
        self.log_pointer.set(LOG(LogMode.ROOT))
        self.cache = {}
        self.context = copy_context()

    def __init__(self, transformer_sets:Iterable):
        self.__setup__()
        options = self.options
        sets = []
        for s in transformer_sets:
            for k,v in s.options.items():
                options[k] = v 
            sets.append(s)
        self.transformer_sets.set(sets)
         
    def get_cache_id(self, node, kwargs)->int:
        return id(node) + self.get_id_contributor_sum(node)

    def get_id_contributor_sum(self, node:Any)->int:
        ''' Cache invalidation based on settings state and node, forwarded to ea settings '''
        res = "0"
        for x in self.options.values():
            res = res + str(x.get_id_contributor(node))
        return int(res)

    def get_transformer(self, node:Any):
        for ts in self.transformer_sets.get():
            transformer = ts.match(self, node)
            if not transformer is None:
                return transformer
        LOG(LogMode.ERROR).execute(self, None, {})
        raise NotImplementedError("Unmatched transformer Target", node)
    
    def transform(self, node:Node, **kwargs)->Any:
        ''' Middle generator creator, executer, cache creator,retrieval '''

        cid = self.get_cache_id(node, kwargs)
        cached = self.cache.get(cid, None)

        if cached is None:
            _transformer : Transformer = self.get_transformer(node)
            context = copy_context()
            ## MAYBE I NEED TO START A GENERATOR IN A CONTEXT?
            cached = CacheEntry(
                context =context,
                transformer_cls = _transformer,
                transformer = self.middle(cid, _transformer, _transformer.transform(self, node), kwargs), 
                steps = {}, 
                completed_result = None,
                completed = False, 
                cid = cid, 
            )
            self.cache[cid]=cached
            l = LOG(LogMode.TRANSFORM, source = node)
            l.execute(self, None, kwargs) ## attaches to log tree
            t = self.c_run(self.log_pointer.set, l)

            try:
                ret, value = cached.context.run(next, cached.transformer)
                if ret:
                    return value
            except StopIteration as e:
                return e.value
            except Exception as e:
                e.add_note("RESULTS SHOULD SHOW HERE")
                self.c_run(self.log_pointer.reset, t)
                if self.c_run(self.log_pointer.get).mode is LogMode.ROOT:
                    e.add_note(self.c_run(self.log_pointer.get).render(self))
                raise e
        
        elif (cached.steps is None) and (kwargs.get("step") in cached.steps.keys()):
            LOG(LogMode.TRANSFORM, source=node, cached=True).execute(self, None, kwargs)
            return cached.steps[kwargs.get("step")]

        else:
            l = LOG(LogMode.TRANSFORM, source = node)
            l.execute(self, None, kwargs) ## attaches to log tree
            t = self.c_run(self.log_pointer.set,l)

        if cached.context is None:
            cached = CacheEntry(
                context = copy_context(), 
                transformer_cls = cached.transformer_cls, 
                transformer = cached.transformer, 
                steps = cached.steps, 
                completed_result = cached.completed_result, 
                completed = cached.completed, 
                cid = cached.cid, 
            )
            self.cache[cid] = cached

        if cached.completed:
            ## and memoized and not restart?
            LOG(LogMode.TRANSFORM, source = node).execute(self, None, kwargs)
            self.c_run(self.log_pointer.reset,t)
            return cached.completed_result

        while True:
            try:
                ret, value = cached.context.run(cached.transformer.send,kwargs)
                if ret:
                    self.c_run(self.log_pointer.reset, t)
                    return value
            except StopIteration as e:
                l.kwargs["result"] = e.value.__repr__()
                self.c_run(self.log_pointer.reset, t)
                return e.value
            except Exception as e:
                self.c_run(self.log_pointer.reset, t)
                if self.c_run(self.log_pointer.get).mode is LogMode.ROOT:
                    e.add_note(self.c_run(self.log_pointer.get).render(self))
                raise e


    def middle(self, cid:int, transformer:Transformer, generator:Generator, kwargs:dict)->Generator[Any,Any,tuple[bool,Any]]:
        '''
        Purpose:
        - Standard interface between (inner-Transformer.transform) to (outer-self.transform)
            - Return (return:bool, value:Any) for outer-self.transform
            - Update input kwargs (contains flag relevent data)
        - Maintain `send_value` between steps
        - Update cache w/a via `self.cleanup`
        - Execute flags
        Notes:
        - Most flags are executed/evaluated here.
            - Some logs are in outer-self.transform
        - kwargs are **updated** each iteration from outer-self.transform.
            - This may cause problems if the step is not "consumed", so the step flag removes the step w/a
        '''
        ## Purpose of this generator is to hold the `send_value` between execution steps.

        send_value = None

        if not isgenerator(generator):
            self.cleanup(cid, generator)
            return generator
        
        yield False, None

        while True:
            try:
                result = generator.send(send_value)
                if isinstance(result,Flag):
                    ret, return_value, send_value = result.execute(self, cid, kwargs)
                    if ret:
                        _kwargs = yield (True, return_value)
                        kwargs.update(_kwargs)
                        del _kwargs
                else:
                    LOG(LogMode.ERROR).execute(self, None, kwargs)
                    raise Exception("Unknown flag;", result)
            except StopIteration as e:
                self.cleanup(cid, e.value)
                return e.value
            except Exception as e:
                LOG(LogMode.ERROR).execute(self, None, kwargs)
                raise e

    def cleanup(self, cid, completed_result:Any):
        cached : CacheEntry = self.cache[cid]
        cls = cached.transformer_cls
        
        if not cls.memoized:
            del self.cache[cid]
            return

        self.cache[cid] = CacheEntry(
                context = None,
                transformer_cls = cls, 
                transformer = None, 
                steps = None if not cls.keep_steps else cached.steps, 
                completed = True, 
                completed_result = completed_result,
                cid = cached.cid,
            )

### LOG RENDERER ###

class _log_transformer(Transformer):
    def match(self, session:Session, node:LOG)->bool:
        return True
    def transform(self, session:Session, node:Log)->Generator[Any, Flag, list[str]]:
        following = []

        for i,x in enumerate(node.children):
            res = yield TRANSFORM(x)
            if (i+1)!=len(node.children):
                following.extend(("    |-"+x for x in res[:1]))
                following.extend(("    | "+x for x in res[1:]))

            else:
                following.extend(("    |-"+x for x in res[:1]))
                following.extend(("      "+x for x in res[1:]))
        
        match node.mode:
            case LogMode.ERROR:
                line = "ERROR " + str(node.kwargs["source"])
            case LogMode.TRANSFORM:
                line = "TRANSFORM " + str(node.kwargs["source"])
            case LogMode.ROOT:
                line = "ROOT "
            case LogMode.NOTE:
                line = "NOTE " + node.kwargs["note"]
        return [line, *following]
class _log_transformer_options(TransformerOptions):
    def __init__(self):
        self.depth = ContextVar("",default=0)
        self.is_last = ContextVar("",default=False)
        
        self.session = ContextVar("",default=None)
log_renderer.set(Session([TransformerSet("LogRenderer::Default", [_log_transformer], {"meta":_log_transformer_options})]))