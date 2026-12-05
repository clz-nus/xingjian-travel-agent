"""Invalidate transient data after replacing a conversation branch."""
def clear_branch_caches(sid):
 from .transport_choices import latest
 from .journeys import options_cache
 from .browse_context import contexts
 latest.pop(sid,None)
 for cache in (options_cache,contexts):
  for key,value in list(cache.items()):
   if value.get('sid')==sid:cache.pop(key,None)
