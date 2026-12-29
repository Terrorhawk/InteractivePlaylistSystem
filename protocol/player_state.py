"""Existing configuration, fallback reconciliation and bounded recovery rules. No HTTP or commit ownership."""
import hashlib
import json
from .ips_remote import IDENTIFIER, VIDEO

def configuration(bridge, version=None):
    if getattr(bridge,'store',None):return bridge.store.configuration(bridge,version)
    # Preserve the server's shuffled order; no catalogue or browser credentials.
    tracks = [{"id": str(t.get("id", "")), "title": str(t.get("title", ""))[:180]}
              for t in bridge.ns.get("fallback_tracks", [])
              if VIDEO.fullmatch(str(t.get("id", "")))][:500]
    digest = hashlib.sha256(json.dumps(tracks, sort_keys=True).encode()).hexdigest()
    result = dict(version=digest, eventId=bridge.event,
                  online=bool(bridge.ns.get("IS_ONLINE", True)),
                  automatic=bool(bridge.get("auto", False)),
                  nextIndex=bridge.ns.get("fallback_index", 0) % max(1, len(tracks)))
    if version != digest:
        result["tracks"] = tracks
    return result

def reconcile(bridge, payload):
    # A local fallback is never evidence that a visitor request was played.
    if not payload.get("offlineFallback"):
        return
    video = payload.get("videoId", "")
    if not VIDEO.fullmatch(video or ""):
        raise ValueError("invalid-fallback-track")
    # Discard stale loads, retaining safety pauses and every unconfirmed request.
    bridge.db.execute("UPDATE commands SET result='expired' WHERE result IS NULL AND json_extract(payload,'$.action')='load'")
    old = bridge.get("reservation")
    if old and old.get("id") == video and not old.get("confirmed"):
        # Do not consume even a same-ID request: it was selected locally.
        bridge.put("reservation", None)
    bridge.put("reservation", dict(id=video, title=payload.get("fallbackTitle", video)[:180],
               origin="local-fallback", confirmed=True, created=bridge.now(), command="local"))
    bridge.put('next_pick', None)
    bridge.ns["current_track"] = dict(id=video, title=payload.get("fallbackTitle", video)[:180])
    # Move the shared fallback cursor past this item when still in the list.
    if getattr(bridge,'store',None):
        index=bridge.store.fallback_position(video)
        if index is not None:bridge.ns['fallback_index']=(index+1)%max(1,len(bridge.ns['fallback_tracks']))
    else:
        for index, track in enumerate(bridge.ns.get("fallback_tracks", [])):
            if track.get("id") == video:
                bridge.ns["fallback_index"] = (index+1) % len(bridge.ns["fallback_tracks"])
                break


def recover(bridge, payload):
    fault = payload.get("fault")
    identifier = payload.get("faultId")
    if fault not in {"stalled", "not-started"} or not isinstance(identifier, str) or not IDENTIFIER.fullmatch(identifier):
        return
    reservation = bridge.get("reservation")
    if not reservation or payload.get("desiredVideoId") != reservation["id"]:
        return
    if not bridge.ns.get("IS_ONLINE", True) or not bridge.get("auto", False):
        return
    # The same observation delivered twice must not issue two commands.
    history = bridge.get("recovery", {})
    if history.get("command") != reservation["command"]:
        history = dict(command=reservation["command"], attempts=0, lastAt=0)
    if history.get("faultId") == identifier or bridge.now()-history["lastAt"] < 35000:
        return
    if bridge.pending():
        return
    if history["attempts"] >= 2:
        bridge.put("auto", False)
        bridge.put("error", "Afspelen blijft vastlopen; automatisch herstel gestopt. Controleer de iPad en start opnieuw via beheer.")
    else:
        # First resume a stuck playing track, then reload the reserved ID once.
        action = "resume" if fault == "stalled" and history["attempts"] == 0 else "load"
        bridge.issue(action, reservation["id"] if action == "load" else None)
        # Give an unconfirmed startup a bounded extra confirmation window.
        if not reservation.get("confirmed"):
            reservation["created"] = bridge.now()
            bridge.put("reservation", reservation)
        history["attempts"] += 1
    history.update(faultId=identifier, lastAt=bridge.now())
    bridge.put("recovery", history)
