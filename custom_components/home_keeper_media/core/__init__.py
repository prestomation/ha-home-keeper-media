"""The pure core of Home Keeper Media: models, rules and transitions.

No module here imports Home Assistant, reads a clock or makes an id. The caller gives
the time and the ids in a :class:`~.transitions.Context`.
"""
