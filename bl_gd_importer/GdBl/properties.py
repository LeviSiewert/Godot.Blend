from __future__ import annotations

import bpy
from enum import Enum
from typing import Any, Type, Iterable

from random import sample
from string import ascii_letters

class UNSET:...

class ReturnType(Enum):
    POINTER = 0
    PROPERTY = 1
    WRAPPED = 2
    EXPORT = 3

class Property_Base(bpy.types.PropertyGroup):
    def store(self, properties:Properties_Base, val:Any):
        raise NotImplementedError()
    def dump(self, properties:Properties_Base):
        raise NotImplementedError()
    def export(self, properties:Properties_Base):
        raise NotImplementedError()
    
class Property_Wrapped:
    _properties : Properties_Base
    _property : Property_Base
    def __init__(self, properties:Property_Base, prop:Property_Base):
        self._properties = properties
        self._properties = prop

    def store(self, val:Any):
        return self._property.store(self._properties, val)
    def dump(self):
        return self._property.dump(self._properties)
    def export(self, *args, **kwargs):
        return self._property.export(self._properties, *args, **kwargs)

class Property_Bin(bpy.types.PropertyGroup):
    data : bpy.props.CollectionProperty #: bpy.props.CollectionProperty(type=...)
    types : tuple[Type] = tuple()
    wrapper : Type|None = None

    @staticmethod
    def _return_type(properties:Properties_Base, bin:Property_Bin, entry:Property_Base, return_type:ReturnType)->Property_Bin|Property_Base|str|Any:
        wrapper :Property_Wrapped|None = bin.wrapper
        match return_type:
            case ReturnType.EXPORT:
                return entry.export(properties)
            case ReturnType.WRAPPED:
                if (wrapper is None):
                    return entry
                return wrapper(properties=properties, prop=entry)
            case ReturnType.POINTER:
                return entry.name
            case ReturnType.PROPERTY:
                return entry
        raise NotImplementedError()

    def bin_items(self, properties:Properties_Base, return_type:ReturnType=ReturnType.WRAPPED):
        for v in self.data:
            yield v.name, self._return_type(properties, self, entry=v, return_type=return_type)

    def bin_values(self, properties:Properties_Base, return_type:ReturnType=ReturnType.WRAPPED):
        for entry in self.data:
            yield self._return_type(properties, self, entry, return_type=return_type)
        
    def bin_keys(self):
        yield from self.data.keys()

    def bin_match(self, properties:Properties_Base, val:Any)->bool:
        return isinstance(val, self.types)

    def bin_store(self, properties:Properties_Base, val:Any, return_type:ReturnType=ReturnType.WRAPPED)->Property_Base:
        entry = self.data.add()
        entry.name = properties.bin_generate_pointer(self)
        entry.store(properties, val)
        return self._return_type(properties, self, entry, return_type=return_type)
        
    def bin_get(self, properties:Properties_Base, ptr:str, default:Any=UNSET, return_type:ReturnType=ReturnType.WRAPPED)->Property_Base|None:
        if ptr == "":
            return None
        entry = self.data.get(ptr, None)
        if (entry is None):
            if not (default is UNSET):
                return default
            raise KeyError(ptr)
        return self._return_type(properties, self, entry, return_type=return_type)

    def bin_remove(self, properties:Properties_Base, ptr:str, not_exist_ok:bool=False)->None:
        if ptr == "":
            return
        entry = self.bin_get(properties, ptr, default=None, return_type=ReturnType.PROPERTY)
        if (entry is None):
            if not_exist_ok:
                return
            raise KeyError(ptr)
        entry.dump(properties)
        self.data.remove(tuple(self.data.keys()).index(entry.name))

    def __contains__(self, key:str):
        return (key in self.data.keys())


class Properties_Base(bpy.types.PropertyGroup):
    _bins : tuple[str]

    def bins(self):
        for k in self._bins:
            yield getattr(self,k)

    def bin_items(self, return_type:ReturnType=ReturnType.WRAPPED):
        for b in self.bins():
            yield from b.bin_items(return_type=return_type)

    def bin_values(self, return_type:ReturnType=ReturnType.WRAPPED):
        for b in self.bins():
            yield from b.bin_values(return_type=return_type)
        
    def bin_keys(self):
        for b in self.bins():
            yield from b.bin_keys()

    def bin_generate_pointer(self, bin:Property_Bin|None=None):
        r = "".join(sample(ascii_letters, 9))
        if r in (keys:=tuple(self.keys())):
            while r in keys:
                r = "".join(sample(ascii_letters, 9))
        return r 

    def bin_match(self, val:Any)->Property_Bin:
        for b in self.bins():
            b : Property_Bin
            if b.bin_match(self, val):
                return b
        raise TypeError(val, val.__class__)
    
    def bin_store(self, val:Any, return_type:ReturnType=ReturnType.WRAPPED)->Property_Base:
        return self.bin_match(val).bin_store(self, val, return_type=return_type)
        
    def bin_get(self, ptr:str, default:Any=UNSET, return_type:ReturnType=ReturnType.WRAPPED)->Property_Base|None:
        if ptr == "":
            return None
        for b in self.bins():
            r = b.bin_get(properties=self, ptr=ptr, default=None, return_type=return_type)
            if not (r is None):
                return r
        if default is UNSET:
            raise KeyError(ptr)
        return default

    def bin_remove(self, ptr:str, not_exist_ok:bool=False)->None:
        if ptr == "":
            return
        for b in self.bins():
            b : Property_Bin
            if ptr in b:
                b.bin_remove(self, ptr)
                return
        if not not_exist_ok:
            raise KeyError(ptr)

    def bin_clear(self):
        for b in self.bins():
            for i in range(len(b.data)):
                b.data.remove(i)

    def clear(self):
        self.bin_clear()


## INT ##

class Property_Int(Property_Base):
    value : bpy.props.IntProperty() #type:ignore
    def store(self, properties, val):
        self.value = int(val)
    def dump(self, properties=None):
        pass
    def export(self, properties=None):
        return self.value

class Property_Bin_Int(Property_Bin):
    data : bpy.props.CollectionProperty(type=Property_Int) #type:ignore
    types = (int,)
    wrapper = None

## FLOAT ##

class Property_Float(Property_Base):
    value : bpy.props.FloatProperty() #type:ignore
    def store(self, properties, val):
        self.value = float(val)
    def dump(self, properties=None):
        pass
    def export(self, properties=None):
        return round(self.value, 5)

class Property_Bin_Float(Property_Bin):
    data : bpy.props.CollectionProperty(type=Property_Float) #type:ignore
    types = (float,)
    wrapper = None


## VECTOR ##

from ..GdPy.core.values import (
    Vector2i as GdVector2i,
    Vector3i as GdVector3i,
    Vector4i as GdVector4i,
    Rect2i as GdRect2i,
    Vector2 as GdVector2,
    Vector3 as GdVector3,
    Vector4 as GdVector4,
    Rect2 as GdRect2,
    Plane as GdPlane,
    Color as GdColor,
    AABB as GdAABB,
    Quaternion as GdQuaternion,
    Transform2D as GdTransform2D,
    Transform3D as GdTransform3D,
    Basis as GdBasis,
    Array as GdArray,
    Dictionary as GdDictionary,
)
from ..GdPy.core.structure import (
    Properties as GdProperties,
)

class Property_Vector(Property_Base):
    subtype : bpy.props.StringProperty() #type:ignore
    ## Not as effecient as an enum, but a bullwark against class name changes.
    subtypes = {
        GdVector2i.__name__.lower() : GdVector2i,
        GdVector3i.__name__.lower() : GdVector3i,
        GdVector4i.__name__.lower() : GdVector4i,
        GdRect2i.__name__.lower() : GdRect2i,
        GdVector2.__name__.lower() : GdVector2,
        GdVector3.__name__.lower() : GdVector3,
        GdVector4.__name__.lower() : GdVector4,
        GdRect2.__name__.lower() : GdRect2,
        GdPlane.__name__.lower() : GdPlane,
        GdColor.__name__.lower() : GdColor,
        GdAABB.__name__.lower() : GdAABB,
        GdQuaternion.__name__.lower() : GdQuaternion,
        GdTransform2D.__name__.lower() : GdTransform2D,
        GdTransform3D.__name__.lower() : GdTransform3D,
        GdBasis.__name__.lower() : GdBasis,
    }

    vector2i : bpy.props.IntVectorProperty(size=2) #type:ignore
    vector3i : bpy.props.IntVectorProperty(size=3) #type:ignore
    vector4i : bpy.props.IntVectorProperty(size=4) #type:ignore
    rect2i : bpy.props.IntVectorProperty(size=4) #type:ignore
    vector2 : bpy.props.FloatVectorProperty(size=2) #type:ignore
    vector3 : bpy.props.FloatVectorProperty(size=3) #type:ignore
    vector4 : bpy.props.FloatVectorProperty(size=4) #type:ignore
    rect2 : bpy.props.FloatVectorProperty(size=4) #type:ignore
    plane : bpy.props.FloatVectorProperty(size=4) #type:ignore
    color : bpy.props.FloatVectorProperty(size=4, subtype="COLOR") #type:ignore
    aabb : bpy.props.FloatVectorProperty(size=6) #type:ignore
    quaternion : bpy.props.FloatVectorProperty(size=4, subtype="QUATERNION") #type:ignore
    transform2d : bpy.props.FloatVectorProperty(size=6) #type:ignore
    transform3d : bpy.props.FloatVectorProperty(size=12) #type:ignore
    basis : bpy.props.FloatVectorProperty(size=9) #type:ignore

    def store(self, properties, val):
        self.value = val

    @property
    def value(self):
        if self.subtype == "":
            return None
        else:
            return getattr(self, self.subtype)
    @value.setter
    def value(self, val):
        if (val is None) and (self.subtype != ""):
            self.property_unset(self.subtype)
            self.property_unset("subtype")
            return
        elif val is None:
            return
        prop = val.__class__.__name__.lower()
        if not (prop in self.subtypes.keys()):
            raise TypeError(val, val.__class__, prop, self.subtypes.keys())
        if self.subtype != "":
            self.property_unset(self.subtype)
        setattr(self, prop, tuple(val))
        self.subtype = prop

    def dump(self, properties=None):
        pass
    def export(self, properties=None):
        if self.subtype == "":
            return None
        return self.subtypes.get(self.subtype, str)(*getattr(self, self.subtype))

    def __iter__(self,):
        yield from getattr(self, self.subtype)

class Property_Bin_Vector(Property_Bin):
    data : bpy.props.CollectionProperty(type=Property_Vector) #type:ignore
    types = (GdVector2i, GdVector3i, GdVector4i, GdRect2i, GdVector2, GdVector3, GdVector4, GdRect2, GdPlane, GdColor, GdAABB, GdQuaternion, GdTransform2D, GdTransform3D, GdBasis)
    wrapper = None

## STRINGS ## 

from ..GdPy.core.values import (
    NodePath as GdNodePath, 
    StringName as GdStringName,
)
from collections import UserString

class Property_String(Property_Base):
    value : bpy.props.StringProperty() #type:ignore
    subtype : bpy.props.StringProperty() #type:ignore
    ## Not as effecient as an enum, but a bullwark against class name changes.
    subtypes = {
        GdNodePath.__class__.__name__.lower():GdNodePath, 
        GdStringName.__class__.__name__.lower():GdStringName,
    }
    def store(self, properties, val):
        self.value = str(val)
        if (st := val.__class__.__name__.lower()) in self.subtypes.keys():
            self.subtype = st
        else:
            self.property_unset("subtype")
    def dump(self, properties=None):
        pass
    def export(self, properties=None):
        return self.subtypes.get(self.subtype, str)(self.value)

class Property_Bin_String(Property_Bin):
    data : bpy.props.CollectionProperty(type=Property_String) #type:ignore
    types = (str, GdNodePath, GdStringName, UserString)
    wrapper = None


## PROMISE

from ..GdPy.core.structure import ( 
    Promise as GdPromise
)
from .promise import (
    Promise as BlPromise
)



class Property_Promise(Property_Base):
    typing : bpy.props.StringProperty() #type:ignore
    data : bpy.props.PointerProperty(type=BlPromise) #type:ignore

class Property_Promise_Wrapped(Property_Wrapped):
    pass

class Property_Bin_Promise(Property_Bin):
    in_types = (GdPromise, BlPromise)
    data : bpy.props.CollectionProperty(type=Property_Promise) #type:ignore
    wrapper : Type = Property_Promise_Wrapped


## ARRAY ## 

class ArrayItem(bpy.types.PropertyGroup):
    ptr : bpy.props.StringProperty() #type:ignore

class Property_Array(Property_Base):
    typing : bpy.props.StringProperty() #type:ignore
    subtype : bpy.props.StringProperty() #type:ignore
    subtypes = {
        GdArray.__name__.lower():GdArray
    }
    data : bpy.props.CollectionProperty(type=ArrayItem) #type:ignore

    def store(self, properties, val:Iterable):
        self.dump(properties)
        for v in val:
           entry = self.data.add()
           entry.ptr = properties.bin_store(val = v, return_type=ReturnType.POINTER)
        if isinstance(val, GdArray):
            self.typing = str(val.typing)
            self.subtype = GdArray.__name__.lower()
        else:
            self.property_unset("typing")
            self.property_unset("subtype")
           
    def dump(self, properties):
        for ptr in self.values(properties=properties, return_type=ReturnType.POINTER):
            properties.bin_remove(ptr, not_exist_ok=True)

    def export(self, properties)->list|Any:
        if self.subtype == "":
            return list(self.values(properties=properties, return_type=ReturnType.EXPORT))
        elif self.subtype == GdArray.__name__.lower():
            return GdArray(self.values(properties=properties, return_type=ReturnType.EXPORT), typing=self.typing)
        else:
            raise KeyError(self.subtype)
            
    def values(self, properties:Properties_Base, return_type:ReturnType=ReturnType.WRAPPED):
        match return_type:
            case ReturnType.POINTER:
                for e in self.data:
                    yield e.ptr
            case ReturnType.EXPORT:
                for e in self.data:
                    d = properties.bin_get(e.ptr, return_type=ReturnType.PROPERTY)
                    if (d is None):
                        yield d
                    else:
                        yield d.export(properties)
            case ReturnType.PROPERTY:
                for e in self.data:
                    yield properties.bin_get(e.ptr, return_type=ReturnType.PROPERTY)
            case ReturnType.WRAPPED:
                    yield properties.bin_get(e.ptr, return_type=ReturnType.WRAPPED)
        
    def __len__(self):
        return len(self.data)
    
    def __contains__(self, item):
        return item in self.data.keys()

class Property_Array_Wrapped(Property_Wrapped):
    pass

class Property_Bin_Array(Property_Bin):
    types = (list, GdArray)
    data : bpy.props.CollectionProperty(type=Property_Array) #type:ignore
    wrapper : Type = Property_Array_Wrapped


class DictItem(bpy.types.PropertyGroup):
    ptr : bpy.props.StringProperty() #type:ignore

class Property_Dict(Property_Base):
    typing : bpy.props.StringProperty() #type:ignore
    subtype : bpy.props.StringProperty() #type:ignore
    subtypes = {
        GdDictionary.__name__.lower():GdDictionary
    }
    data : bpy.props.CollectionProperty(type=ArrayItem) #type:ignore

    def store(self, properties, val:Iterable|dict):
        self.dump(properties)

        if hasattr(val,"items"):
            iterable = val.items()
        else:
            iterable = val

        for k,v in iterable:
            e = self.data.add()
            e.name = properties.bin_store(k, return_type=ReturnType.POINTER)
            e.ptr = properties.bin_store(v, return_type=ReturnType.POINTER)

        if isinstance(val, GdDictionary):
            self.subtype = GdDictionary.__name__.lower()
            self.typing = str(val.typing)
        else:
            self.property_unset("subtype")
            self.property_unset("typing")

    def dump(self, properties):
        for k,v in self.items(properties, return_type = ReturnType.POINTER):
            properties.bin_remove(k)
            properties.bin_remove(v)

    def export(self, properties)->dict|GdDictionary:
        if self.subtype != "":
            return GdDictionary(dict(self.items(properties, return_type = ReturnType.EXPORT)),typing=self.typing)
        return dict(self.items(properties, return_type = ReturnType.EXPORT))

    def items(self, properties:Properties_Base, return_type:ReturnType=ReturnType.WRAPPED):
        if return_type is ReturnType.POINTER:
            for e in self.data:
                yield e.name, e.ptr
            return
        for e in self.data:
            yield properties.bin_get(e.name, return_type=return_type), properties.bin_get(e.ptr, return_type=return_type)

    def values(self, properties:Properties_Base, return_type:ReturnType=ReturnType.WRAPPED):
        if return_type is ReturnType.POINTER:
            for e in self.data:
                yield e.ptr
            return
        for e in self.data:
            yield properties.bin_get(e.ptr, return_type=return_type)

    def keys(self, properties:Properties_Base, return_type:ReturnType=ReturnType.WRAPPED):
        if return_type is ReturnType.POINTER:
            for e in self.data:
                yield e.name
            return
        for e in self.data:
            yield properties.bin_get(e.name, return_type=return_type)

    def __len__(self):
        return len(self.data)

    def __contains__(self, item):
        return (item in self.keys(properties=None, return_type=ReturnType.POINTER)) or (item in self.values(properties=None, return_type=ReturnType.POINTER)) 

class Property_Dict_Wrapped(Property_Dict):
    pass

class Property_Bin_Dict(Property_Bin):
    types = (dict, GdDictionary)
    data : bpy.props.CollectionProperty(type=Property_Dict) #type:ignore
    wrapper : Type = Property_Dict_Wrapped

class Properties(Properties_Base):
    _bins = ("bin_float", "bin_int", "bin_vector", "bin_string", "bin_array", "bin_dict")
    # _bins = ( "bin_float", "bin_int", "bin_vector", "bin_string", "bin_promise", "bin_array", )

    bin_int : bpy.props.PointerProperty(type=Property_Bin_Int) #type:ignore
    bin_float : bpy.props.PointerProperty(type=Property_Bin_Float) #type:ignore
    bin_vector : bpy.props.PointerProperty(type=Property_Bin_Vector) #type:ignore
    bin_string : bpy.props.PointerProperty(type=Property_Bin_String) #type:ignore
    bin_array : bpy.props.PointerProperty(type=Property_Bin_Array) #type:ignore
    bin_dict : bpy.props.PointerProperty(type=Property_Bin_Dict) #type:ignore
    # # bin_promise : bpy.props.PointerProperty(type=Property_Bin_Promise) #type:ignore

    data : bpy.props.CollectionProperty(type=ArrayItem) #type:ignore

    
    def store(self, val:Iterable|dict|GdProperties):
        if isinstance(val, (dict, GdProperties)):
            val = val.items()
        for k,v in val:
            self[k] = v
    
    def dump(self):
        val = self.export()
        self.clear()
        return val
    
    def export(self)->dict|Properties:
        return GdProperties({k:v for k,v in self.items(return_type=ReturnType.EXPORT)})
    
    def items(self, return_type:ReturnType=ReturnType.WRAPPED):
        for e in self.data.values():
            yield e.name, self.bin_get(e.ptr, default=None,return_type=return_type)
    
    def values(self, return_type:ReturnType=ReturnType.WRAPPED):
        yield from self.bin_values(return_type=return_type)
    
    def keys(self):
        yield from self.data.keys()
        
    def set(self, k, v, return_type=ReturnType.WRAPPED):
        if k in self.data.keys():
            e = self.data[k]
        else:
            e = self.data.add()
            e.name = k
        e.ptr = self.bin_store(v, return_type=ReturnType.POINTER)
        if return_type is ReturnType.POINTER:
            return e
        else:
            return self.get(e.ptr, return_type=return_type)
    
    def get(self, k, default=UNSET, return_type=ReturnType.WRAPPED):
        if not k in self.data.keys():
            raise KeyError(k)
        e = self.data[k]
        return self.bin_get(e.ptr, default=default, return_type=return_type)

    def __len__(self):
        return sum((len(getattr(self, x)) for x in self._bins))

    def __setitem__(self,k,v):
        self.set(k,v, return_type=ReturnType.POINTER)
    
    def __getitem__(self,k):
        return self.get(k)

    def __delitem__(self,k):
        ptr = self.get(k, return_type=ReturnType.POINTER)
        self.bin_remove(k)
        del self.data[k]

        
    # def _dif(self, other):
    #     if not (isinstance(other, Properties)):
    #         raise ValueError(other.__class__, self.__class__)
    #     keys = set(*other.keys(), self.keys())
    #     return {k:(getattr(value,k,"N/A"),getattr(self,k,"N/A")) for k in keys if (getattr(value,k) != getattr(self,k))}



classes = [
    Property_Int,
    Property_Bin_Int,
    Property_Float,
    Property_Bin_Float,
    Property_Vector,
    Property_Bin_Vector,
    Property_String,
    Property_Bin_String,
    Property_Promise,
    Property_Bin_Promise,
    ArrayItem,
    Property_Array,
    Property_Bin_Array,
    DictItem,
    Property_Dict,
    Property_Bin_Dict,
    Properties,
]


def register():
    for c in classes:
        try:
            bpy.utils.register_class(c)
            for l,n in getattr(c, "attach", tuple()):
                setattr(l, n, bpy.props.PointerProperty(type=c))
        except Exception as e:
            raise Exception("test failed;", c, e)

def unregister():
    for c in reversed(classes):
        bpy.utils.unregister_class(c)
        for l,n in reversed(getattr(c, "attach", tuple())):
            delattr(l, n)