package com.ogcorps.xstream;

import androidx.media3.common.*;
import androidx.media3.common.util.UnstableApi;
import java.util.*;
import org.json.JSONArray;

/** Snapshot of playable tracks. Indices in the modal refer only to this playback. */
@UnstableApi
final class PlaybackTracks {
  private final Map<Integer, List<TrackSelectionOverride>> tracks = new HashMap<>();

  JSONArray describe(Player player, int type) {
    List<TrackSelectionOverride> options = new ArrayList<>();
    tracks.put(type, options);
    JSONArray descriptions = new JSONArray();
    for (Tracks.Group group : player.getCurrentTracks().getGroups()) {
      if (group.getType() != type) continue;
      for (int i = 0; i < group.length && options.size() < 128; i++) {
        if (!group.isTrackSupported(i)) continue;
        Format f = group.getTrackFormat(i);
        String name = f.label == null ? "" : f.label.trim();
        if (name.isEmpty() && f.language != null && !f.language.equals("und")) {
          name = Locale.forLanguageTag(f.language).getDisplayName(new Locale("es"));
        }
        if (name.isEmpty()) name = type == C.TRACK_TYPE_TEXT ? "Subtítulos" : "Audio original";
        if (f.channelCount > 0) name += f.channelCount == 6 ? " · 5.1" : " · " + f.channelCount + " ch";
        options.add(new TrackSelectionOverride(group.getMediaTrackGroup(), i));
        String title = options.size() + " · " + name;
        descriptions.put(TvActivity.obj("name", title.substring(0, Math.min(90, title.length())),
                                      "selected", group.isTrackSelected(i)));
      }
    }
    return descriptions;
  }

  void select(Player player, int type, int index) {
    List<TrackSelectionOverride> options = tracks.get(type);
    boolean off = type == C.TRACK_TYPE_TEXT && index == -1;
    if (!off && (options == null || index < 0 || index >= options.size())) return;
    TrackSelectionParameters.Builder params = player.getTrackSelectionParameters().buildUpon()
        .clearOverridesOfType(type).setTrackTypeDisabled(type, off);
    if (!off) params.setOverrideForType(options.get(index));
    player.setTrackSelectionParameters(params.build());
  }
}
