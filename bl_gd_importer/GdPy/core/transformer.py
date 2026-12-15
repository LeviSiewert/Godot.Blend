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

    source : str = '...' ## {source} -> ...
    result : str = '...' ## -> {result}
    step   : str = '' ## {source} @step -> 
    complete   : bool = False ## ~> vs -> 
    from_cache : bool = False ## -> vs -C>
    interupted : bool = False ## -> vs -!>
    transformer_cls : Type = None
    note : str = '' ### |- NOTE: ... or |- ERROR: ... 
    history : Iterable[Log] = tuple() ### |- \\ A1 ~> A2 ~> A3

    children : list[LOG]
    parent : LOG|None = None

    def __init__(self, mode:LogMode, **kwargs):
        self.mode = mode
        self.children = []
        self.update(**kwargs)

    def execute(self, session:Session, cid:int, settings:dict)->tuple[bool,Any,Any]:
        session.current_log_ptr.children.append(self)
        self.parent = session.current_log_ptr
        ## if not retrieved via session.context, this would attach itself to the incorrect node in many circumstances
        return False, None, None
    
    def update(self, **kwargs):
        for k,v in kwargs.items():
            setattr(self, k, v)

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
                cache = session.cache[cid]
                assert not (cache.steps is None)
                cache.steps[self.name] = self.value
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
    use_steps : bool = True
    keep_steps : bool = False
    step_return_completed : bool = True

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

    def __repr__(self)->str:
        return self.name

class TransformerOptions():
    ''' Generic container that stores context var settings & returns cache hash contribution '''
    
    def get_id_contributor(self, node:Any)->int:
        return 0

CacheEntry = namedtuple("CacheEntry", ["cid","ctx","cls","gen","steps","completed","completed_result"])


class Session():    
    '''  
    - The root object hosting Transformer Sets, Options and is the interface for transformation
    - Rules per cache are on the `Transformer` instances
    - General settings are expressed via TransformerOption instances
    - Holds a log tree, which are session ordered & nested data conversion
    '''
    # flag_dump_cached_on_complete : bool = false

    cache : dict[int, CacheEntry]
    transformer_sets : ContextVar[Iterable[TransformerSet]] 

    context : Context = None
    transformer_sets : ContextVar[Iterable[TransformerSet]]
    cache : dict[str, CacheEntry]
    options : ContextVar[dict[str, Transformer_Options]]
    log_ptr : ContextVar[LOG]

    def c_run(self, func, *args, **kwargs):
        return self.context.run(func, *args, **kwargs)
         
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
        raise NotImplementedError("Unmatched transformer Target", node.__class__, node, self.transformer_sets.get() )
    
    def __setup__(self):
        self.transformer_sets = ContextVar("", default = tuple())
        self._options = ContextVar("", default={})
        self.log_ptr = ContextVar("", default=LOG(LogMode.ROOT))
        self.cache = {}
    
    @property
    def options(self)->dict:
        return self.c_run(self._options.get)

    def __init__(self, transformer_sets:Iterable[TransformerSet]):
        self.__setup__()

        _options = {}
        for s in transformer_sets:
            for k,v in s.options.items():
                _options[k] = v 
        self.transformer_sets.set(tuple(transformer_sets))
        self._options.set(_options)

        self.context = copy_context()

    def transform(self, node:Any, **kwargs):
        ''' IE outer '''
        with self.transform_log(options=kwargs, source=node.__repr__()) as log:

            cid = self.get_cache_id(node, kwargs)
            
            if cid in self.cache.keys():
                cache = self.cache[cid]
                cls = cache.cls

                ## Step fullfilled already:
                if (not (cache.steps is None)) and (kwargs.get("step", None) in cache.steps.keys()):
                    res = cache.steps[kwargs["step"]]
                    log.update(cached=True, result=res.__repr__(), step=kwargs.get("step", None))
                    return res
                # completed && cls.return_completed:
                elif (cache.completed) and (cls.step_return_completed):
                    res = cache.completed_result
                    log.update(cached=True, result=res.__repr__(), completed=True, step=kwargs.get("step", None))
                    return res
                # completed and restart forced:
                # elif (cache.completed) and (cls.restart_generator):
                
                ## Otherwise continue to main loop

            else:
                cls = self.get_transformer(node)

                if not isgeneratorfunction(cls.transform):
                    ## is not generator function:
                    res = cls.transform(self, node)
                    self.cache[cid]=CacheEntry(
                        cid = cid,
                        ctx = None,
                        cls = cls,
                        gen = None,
                        completed = True,
                        completed_result = res,
                        steps = None,
                    )
                    self.cleanup(cid, res)
                    return res

                ## Start generator:
                cache = CacheEntry(
                    cid = cid,
                    gen = self.middle(cid, cls, cls.transform(self, node)),
                    ctx = copy_context(), #w/ context in cache this will keep ctx from first generator creation
                    cls = cls,
                    steps = {} if cls.use_steps else None,
                    completed = False,
                    completed_result = None,
                )
                next(cache.gen)
                ## Goto first yield, allows insertion of kwargs
                self.cache[cid] = cache

            gen = cache.gen
            context = cache.ctx
            kwargs["context"] = context

            ## Primary middle consumption loop:

            while True:
                try:
                    ret, value = gen.send(kwargs) ## Will enter context within middle.
                    if ret:
                        log.update(result=value.__repr__(), complete=False)
                        return value
                except StopIteration as e:
                    log.update(result=e.value.__repr__(), complete=True)
                    return e.value
                except Exception as e:
                    LOG(LogMode.ERROR, note=e).execute(self, cid, kwargs)
                    if self.current_log_ptr.parent.mode == LogMode.ROOT:
                        e.add_note(self.current_log_ptr.render(self))
                    raise e
            
            raise Exception("How did you get here???")
    
    def middle(self, cid:int, cls, gen:Generator)->Generator[tuple[bool,Any], dict, Any]:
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
        send_value = None

        kwargs = yield ## Generator intial value, required by next() b4 I can send kwargs

        while True:
            context = kwargs["context"] ## CAN/WILL change per iteration, via different transform iterations
            
            try:
                result = context.run(gen.send , send_value)
                if isinstance(result, Flag):
                    ret, ret_value, send_value = context.run(result.execute, self, cid, kwargs)
                    if ret:
                        ## Meaning return transform function!
                        _kwargs = yield (True, ret_value)
                        kwargs.update(_kwargs)
                        del _kwargs
                else:
                    raise Exception("Unknown Flag;", result)
            except StopIteration as e:
                self.cleanup(cid, e.value)
                return e.value
            except Exception as e:
                LOG(LogMode.ERROR, note="Error", obj=e).execute(self, cid, kwargs)
                raise

    def cleanup(self, cid, completed_result:Any):
        cached : CacheEntry = self.cache[cid]
        cls = cached.cls
        
        if not cls.memoized:
            del self.cache[cid]
            return

        self.cache[cid] = CacheEntry(
                cid = cached.cid,
                cls = cls, 
                gen = None, 
                steps = None if (not cls.keep_steps) else cached.steps, 
                ctx = None,
                completed = True, 
                completed_result = completed_result,
            )

    @contextmanager
    def transform_log(self, options, **kwargs)->Generator[LOG,None,None]:
        ''' Auxilery function, Manage transform log lifespan '''
        log = LOG(LogMode.TRANSFORM, **kwargs)
        log.execute(self, None, options) ## attach to current parent.children
        token = self.context.run(self.log_ptr.set, log)
        yield log
        self.context.run(self.log_ptr.reset, token)

    @property
    def current_log_ptr(self)->LOG:
        return self.context.run(self.log_ptr.get)



### LOG RENDERER ###

class _log_transformer(Transformer):
    def match(self, session:Session, node:LOG)->bool:
        return True

    def transform(self, session:Session, node:Log)->Generator[Any, Flag, list[str]]:
        following = []

        for i,x in enumerate(node.children):
            res = yield TRANSFORM(x)
            if (i+1)!=len(node.children):
                following.extend(("    |- "+x for x in res[:1]))
                following.extend(("    | "+x for x in res[1:]))

            else:
                following.extend(("    |- "+x for x in res[:1]))
                following.extend(("       "+x for x in res[1:]))
        
        match node.mode:
            case LogMode.ERROR:
                line = self.render_ERROR(node)
            case LogMode.TRANSFORM:
                line = self.render_TRANSFORM(node)
            case LogMode.ROOT:
                line = self.render_ROOT(node)
            case LogMode.NOTE:
                line = self.render_NOTE(node)
        return [*line, *following]

    def render_ERROR(self, node)->str:
        return ["ERROR " + str(node.note)]

    def render_TRANSFORM(self, node)->str:
        return [
            " ".join(filter(lambda x: x != "",[
                node.source,
                f"@{node.step}" if node.step else "",
                "".join ([
                    "~" if not node.complete else "-",
                    "C" if node.from_cache else "",
                    "!" if node.interupted else "",
                    ">" 
                ]),
                node.result,
                "" if node.transformer_cls is None else f"via {node.transformer_cls.__class__.__name__}"
            ])),
        ]

    def render_ROOT(self, node)->str:
        return ["ROOT"]

    def render_NOTE(self, node)->str:
        return ["NOTE " + node.note]

class _log_transformer_options(TransformerOptions):
    def __init__(self):
        self.depth = ContextVar("",default=0)
        self.is_last = ContextVar("",default=False)
        
        self.session = ContextVar("",default=None)
log_renderer.set(Session([TransformerSet("LogRenderer::Default", [_log_transformer], {"meta":_log_transformer_options})]))