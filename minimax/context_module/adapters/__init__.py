"""Adapter namespace; production adapters are M2 skeletons."""

from .powercontext.adapter import PowerContextAdapter
from .seekdb.adapter import SeekDBAdapter

__all__ = ["PowerContextAdapter", "SeekDBAdapter"]