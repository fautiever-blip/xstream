package com.ogcorps.xstream;

import android.app.Activity;
import android.graphics.*;
import android.graphics.drawable.GradientDrawable;
import android.media.MediaCodecInfo;
import android.media.MediaCodecList;
import android.media.MediaFormat;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.os.SystemClock;
import android.text.TextUtils;
import android.util.Log;
import android.util.LruCache;
import android.view.*;
import android.widget.*;
import androidx.media3.common.*;
import androidx.media3.common.util.UnstableApi;
import androidx.media3.datasource.okhttp.OkHttpDataSource;
import androidx.media3.exoplayer.DefaultLoadControl;
import androidx.media3.exoplayer.ExoPlayer;
import androidx.media3.exoplayer.hls.HlsMediaSource;
import androidx.media3.ui.PlayerView;
import java.io.*;
import java.nio.charset.StandardCharsets;
import java.util.*;
import java.util.concurrent.*;
import java.util.function.Consumer;
import okhttp3.*;
import org.json.JSONArray;
import org.json.JSONObject;

@UnstableApi
public final class TvActivity extends Activity {
  static final String HOST = "https://ogcorps.com";
  static final String TAG = "XstreamTV";
  static final MediaType JSON_MEDIA = MediaType.get("application/json; charset=utf-8");
  final Handler ui = new Handler(Looper.getMainLooper());
  final ExecutorService io = Executors.newFixedThreadPool(3);
  final ThreadPoolExecutor pictures = (ThreadPoolExecutor) Executors.newFixedThreadPool(8);
  OkHttpClient apiHttp, slowApiHttp, imgHttp, mediaHttp;
  Cache httpCache;
  final LruCache<String, Bitmap> cache =
      new LruCache<String, Bitmap>(20 * 1024 * 1024) {
        protected int sizeOf(String k, Bitmap b) {
          return b.getByteCount();
        }
      };
  final Map<String, Typeface> fonts = new HashMap<>();
  final Map<String, JSONObject> actions = new LinkedHashMap<>();
  final Map<String, View> fills = new HashMap<>();
  final ArrayDeque<Entry> stack = new ArrayDeque<>();
  final Runnable pulse =
      new Runnable() {
        public void run() {
          if (clock != null)
            clock.setText(
                android.text.format.DateFormat.format("HH:mm", System.currentTimeMillis()));
          if (!token.isEmpty()) {
            report();
            request(
                "events",
                obj("name", "heartbeat"),
                response -> {
                  if (response.optInt("_status") == 401) expired();
                });
          }
          ui.postDelayed(this, 30000);
        }
      };

  static final class Entry {
    JSONObject state;
    String focus;

    Entry(JSONObject s, String f) {
      state = s;
      focus = f;
    }
  }

  FrameLayout host, canvas, page, fixed, scrolling, pair;
  PlayerView video;
  FrameLayout liveBanner;
  boolean browsing, previewPending;
  ChannelWindow channels;
  ViewerScreens screens;
  boolean changingSection,enterSection;
  int startupMs=-1;
  String activeCodec="";
  int tuneEpoch;
  final Runnable hideBanner = () -> liveBanner.setVisibility(View.GONE);
  ExoPlayer player;
  View frame, highlight;
  TextView clock, pinText, notice;
  JSONObject state = obj("page", "0202"), playing, view;
  String token = "", focus = "", last = "", pin = "", prefs = "000000";
  boolean busy, failed, linking, overlay, hevcSupported, firstFrameSent, triedFallback, nextEpPreloaded;
  int generation, videoDepth;
  long playStartMs;
  String fallbackPath = "", lastPreloadTag = "";
  long lastPreloadMs;
  JSONObject pendingPreload;
  final Runnable firePreload = () -> {
    if (pendingPreload == null || token.isEmpty()) return;
    JSONObject body = pendingPreload;
    String tag = body.optString("kind") + ":" + body.optString("item") + ":" + body.optInt("episode", 1);
    long now = SystemClock.elapsedRealtime();
    if (tag.equals(lastPreloadTag) && now - lastPreloadMs < 25_000L) return;
    lastPreloadTag = tag;
    lastPreloadMs = now;
    request("tv/preload", body, r -> {});
  };
  Entry beforeVideo;

  final PlaybackTracks tracks = new PlaybackTracks();
  String privateAccess = "";
  final Runnable lockIdle = () -> {
    if (!privateAccess.isEmpty() && playing == null) leavePrivate();
  };

  static JSONObject obj(Object... entries) {
    JSONObject o = new JSONObject();
    try {
      for (int n = 0; n < entries.length; n += 2) o.put((String) entries[n], entries[n + 1]);
    } catch (Exception e) {
      throw new IllegalArgumentException(e);
    }
    return o;
  }

  static void put(JSONObject data, String key, Object value) {
    try {
      data.put(key, value);
    } catch (Exception e) {
      throw new IllegalArgumentException(e);
    }
  }

  static boolean detectHevc() {
    try {
      MediaCodecList list = new MediaCodecList(MediaCodecList.REGULAR_CODECS);
      for (MediaCodecInfo info : list.getCodecInfos()) {
        if (info.isEncoder()) continue;
        for (String type : info.getSupportedTypes()) {
          if (MediaFormat.MIMETYPE_VIDEO_HEVC.equalsIgnoreCase(type)) return true;
        }
      }
    } catch (Exception ignored) {}
    return false;
  }

  void initHttp() {
    if (apiHttp != null) return;
    Dispatcher dispatcher = new Dispatcher();
    dispatcher.setMaxRequests(32);
    dispatcher.setMaxRequestsPerHost(16);
    ConnectionPool pool = new ConnectionPool(8, 5, TimeUnit.MINUTES);
    httpCache = new Cache(new File(getCacheDir(), "http-cache"), 48L * 1024L * 1024L);
    OkHttpClient base =
        new OkHttpClient.Builder()
            .connectionPool(pool)
            .dispatcher(dispatcher)
            .protocols(Arrays.asList(Protocol.HTTP_2, Protocol.HTTP_1_1))
            .connectTimeout(8, TimeUnit.SECONDS)
            .readTimeout(22, TimeUnit.SECONDS)
            .writeTimeout(15, TimeUnit.SECONDS)
            .retryOnConnectionFailure(true)
            .build();
    apiHttp = base.newBuilder().followRedirects(false).followSslRedirects(false).build();
    slowApiHttp =
        apiHttp.newBuilder().readTimeout(98, TimeUnit.SECONDS).callTimeout(105, TimeUnit.SECONDS).build();
    imgHttp = base.newBuilder().cache(httpCache).readTimeout(15, TimeUnit.SECONDS).build();
    mediaHttp = base.newBuilder().readTimeout(15, TimeUnit.SECONDS).build();
  }

  @Override
  public void onCreate(Bundle saved) {
    super.onCreate(saved);
    initHttp();
    hevcSupported = detectHevc();
    token = DeviceSession.read(this);
    getWindow().getDecorView().setSystemUiVisibility(5894);
    host = new FrameLayout(this);
    host.setBackgroundColor(Color.BLACK);
    setContentView(host);
    video = new PlayerView(this);
    host.addView(video, new FrameLayout.LayoutParams(-1, -1));
    video.setVisibility(View.GONE);
    canvas = group(host);
    canvas.setBackgroundColor(Color.rgb(9, 9, 11));
    canvas.setPivotX(0);
    canvas.setPivotY(0);
    host.addOnLayoutChangeListener(
        (v, l, t, r, b, ol, ot, or, ob) -> {
          float scale = Math.min((r - l) / 1920f, (b - t) / 1080f);
          canvas.setScaleX(scale);
          canvas.setScaleY(scale);
          canvas.setTranslationX((r - l - 1920 * scale) / 2);
          canvas.setTranslationY((b - t - 1080 * scale) / 2);
        });
    liveBanner = group(canvas);
    liveBanner.setVisibility(View.GONE);
    page = group(canvas);
    frame = new View(this);
    GradientDrawable outline = new GradientDrawable();
    outline.setStroke(5, Color.rgb(250, 250, 252));
    outline.setCornerRadius(12);
    frame.setBackground(outline);
    canvas.addView(frame, params(0, 0, 0, 0));
    pair = group(canvas);
    pair.setVisibility(View.GONE);
    notice = label(canvas, 306, 900, 1308, 93, "", 30, "FAFAFC", "DMSans-SemiBold", "center");
    notice.setBackgroundColor(0xff25252d);
    notice.setVisibility(View.GONE);
    image(page, 720, 456, 480, 122, "logo");
    screens=new ViewerScreens(this);
    notice.bringToFront();
    screens.open("profiles");
    load();
  }

  static FrameLayout.LayoutParams params(int x, int y, int w, int h) {
    FrameLayout.LayoutParams p = new FrameLayout.LayoutParams(w, h);
    p.leftMargin = x;
    p.topMargin = y;
    return p;
  }

  FrameLayout group(FrameLayout parent) {
    FrameLayout g = new FrameLayout(this);
    parent.addView(g, params(0, 0, 1920, 1080));
    return g;
  }

  int color(String raw) {
    if (raw.length() == 8) raw = raw.substring(6) + raw.substring(0, 6);
    return Color.parseColor("#" + raw);
  }

  View box(FrameLayout p, int x, int y, int w, int h, String color) {
    View v = new View(this);
    v.setBackgroundColor(color(color));
    p.addView(v, params(x, y, w, h));
    return v;
  }

  TextView label(
      FrameLayout p,
      int x,
      int y,
      int w,
      int h,
      String text,
      int size,
      String col,
      String font,
      String align) {
    TextView v = new TextView(this);
    Typeface tf = fonts.get(font);
    if (tf == null) {
      tf = Typeface.createFromAsset(getAssets(), font + ".ttf");
      fonts.put(font, tf);
    }
    v.setTypeface(tf);
    v.setTextSize(0, size);
    v.setTextColor(color(col));
    v.setIncludeFontPadding(false);
    v.setEllipsize(TextUtils.TruncateAt.END);
    v.setMaxLines(h >= size * 2.5 ? Math.max(1, (int) (h / (size * 1.3))) : 1);
    v.setGravity(
        Gravity.CENTER_VERTICAL
            | ("center".equals(align)
                ? Gravity.CENTER_HORIZONTAL
                : "right".equals(align) ? Gravity.RIGHT : Gravity.LEFT));
    v.setText(text);
    p.addView(v, params(x, y, w, h));
    return v;
  }

  void image(FrameLayout p, int x, int y, int w, int h, String src) {
    ImageView v = new ImageView(this);
    boolean remote = src.startsWith("https://") || src.startsWith("/");
    v.setScaleType(
        src.equals("gradient")
            ? ImageView.ScaleType.FIT_XY
            : src.startsWith("https://") && h > 80
                ? ImageView.ScaleType.CENTER_CROP
                : ImageView.ScaleType.FIT_CENTER);
    p.addView(v, params(x, y, w, h));
    String key = src + "@" + w;
    Bitmap old = cache.get(key);
    if (old != null) {
      v.setImageBitmap(old);
      return;
    }
    int epoch = generation;
    pictures.execute(
        () -> {
          try {
            byte[] bytes = null;
            if (!remote) {
              try (InputStream in = getAssets().open(src + ".png")) {
                bytes = read(in, 10000000);
              }
            } else {
              String url = src.startsWith("/") ? HOST + src : src;
              for (int attempt = 0; attempt < 2 && bytes == null; attempt++) {
                Request req = new Request.Builder().url(url).build();
                try (Response resp = imgHttp.newCall(req).execute()) {
                  if (!resp.isSuccessful() || resp.body() == null) {
                    if (attempt == 0 && resp.code() >= 500) continue;
                    Log.w(TAG, "img http " + resp.code() + " url=" + url);
                    return;
                  }
                  try (InputStream in = resp.body().byteStream()) {
                    bytes = read(in, 10000000);
                  }
                } catch (IOException ioe) {
                  if (attempt == 1) {
                    Log.w(TAG, "img io fail url=" + url + ": " + ioe.getMessage());
                    return;
                  }
                }
              }
            }
            if (bytes == null) return;
            Bitmap result = decodeBitmap(bytes, w, h);
            if (result == null) {
              Log.w(TAG, "img decode null len=" + bytes.length + " src=" + src);
              return;
            }
            if (!src.contains("qr.png")) cache.put(key, result);
            ui.post(
                () -> {
                  if (epoch == generation && !isDestroyed()) v.setImageBitmap(result);
                });
          } catch (Exception e) {
            Log.w(TAG, "img err src=" + src + ": " + e.getMessage());
          }
        });
  }

  static Bitmap decodeBitmap(byte[] bytes, int w, int h) {
    BitmapFactory.Options opt = new BitmapFactory.Options();
    opt.inJustDecodeBounds = true;
    BitmapFactory.decodeByteArray(bytes, 0, bytes.length, opt);
    if (opt.outWidth <= 0 || opt.outHeight <= 0) return null;
    opt.inJustDecodeBounds = false;
    opt.inSampleSize = 1;
    while (opt.outWidth / opt.inSampleSize > w * 2
        || opt.outHeight / opt.inSampleSize > Math.max(256, h * 3)) opt.inSampleSize *= 2;
    return BitmapFactory.decodeByteArray(bytes, 0, bytes.length, opt);
  }

  static byte[] read(InputStream input, int max) throws IOException {
    ByteArrayOutputStream out = new ByteArrayOutputStream();
    byte[] buf = new byte[8192];
    int count;
    while ((count = input.read(buf)) != -1) {
      if (out.size() + count > max) throw new IOException("Respuesta demasiado grande");
      out.write(buf, 0, count);
    }
    return out.toByteArray();
  }

  void request(String path, JSONObject data, Consumer<JSONObject> done) {
    final String secret = token;
    io.execute(
        () -> {
          JSONObject result;
          try {
            Request.Builder rb =
                new Request.Builder()
                    .url(HOST + "/api/v1/" + path)
                    .post(RequestBody.create(data.toString().getBytes(StandardCharsets.UTF_8), JSON_MEDIA));
            if (!secret.isEmpty()) rb.header("Authorization", "Bearer " + secret);
            OkHttpClient client = path.contains("playback/") ? slowApiHttp : apiHttp;
            try (Response resp = client.newCall(rb.build()).execute()) {
              int status = resp.code();
              ResponseBody body = resp.body();
              result =
                  status == 204 || body == null
                      ? obj()
                      : new JSONObject(
                          new String(read(body.byteStream(), 1500000), StandardCharsets.UTF_8));
              put(result, "_status", status);
            }
          } catch (Exception e) {
            result = obj("_status", 0, "detail", "No se pudo conectar con Xstream");
          }
          JSONObject answer = result;
          ui.post(
              () -> {
                if (!isDestroyed() && token.equals(secret)) done.accept(answer);
              });
        });
  }

  final Runnable hide = () -> notice.setVisibility(View.GONE);

  void toast(String t) {
    notice.setText(t);
    notice.setVisibility(View.VISIBLE);
    ui.removeCallbacks(hide);
    ui.postDelayed(hide, 3200);
  }

  void lockPrivate() {
    if (privateAccess.isEmpty()) return;
    String old = privateAccess;
    privateAccess = "";
    ui.removeCallbacks(lockIdle);
    cache.evictAll();
    page.removeAllViews();
    request("tv/lock", obj("access", old), ignored -> {});
  }

  void leavePrivate() {
    if (player != null) release();
    overlay = false;
    lockPrivate();
    showPage();
    navigate(obj("page", "0202"), "home");
  }

  void load() {
    if(!overlay)channels=null;
    ui.removeCallbacks(firePreload);
    pendingPreload = null;
    String screen = state.optString("page");
    boolean restricted = screen.equals("1201") || screen.equals("1202");
    if (!restricted && !overlay) lockPrivate();
    boolean guide = screen.equals("0201") || screen.equals("0302") || screen.equals("0303");
    if (!guide && !overlay && (browsing || previewPending)) {
      release();
      showPage();
    }
    JSONObject body = obj("client", 6, "hevc", hevcSupported);
    if (guide && isChannel()) put(body, "tuned", playing.optString("item"));
    for (Iterator<String> it = state.keys(); it.hasNext(); ) {
      String name = it.next();
      put(body, name, state.opt(name));
    }
    if (restricted) {
      put(body, "access", privateAccess);
      ui.removeCallbacks(lockIdle);
      ui.postDelayed(lockIdle, 15 * 60_000L);
    }
    if (player != null && (screen.equals("0409") || screen.equals("0509"))) {
      put(body, "audio", tracks.describe(player, C.TRACK_TYPE_AUDIO));
      put(body, "subtitles", tracks.describe(player, C.TRACK_TYPE_TEXT));
    }
    busy = true;
    pin = "";
    int epoch = ++generation;
    request(
        "tv/view",
        body,
        data -> {
          if (generation != epoch) return;
          changingSection=false;
          busy = false;
          failed = data.optJSONArray("nodes") == null;
          if (failed) {
            toast("No se pudo abrir la pantalla. Pulsa OK para reintentar.");
            return;
          }
          if (!data.optBoolean("linked") && !token.isEmpty()) clearSession();
          view = data;
          prefs = data.optString("prefs", "000000");
          draw();
          if (data.optBoolean("liveGuide") && actions.containsKey("channel0"))
            channels=new ChannelWindow(this);
          if(enterSection) {
            enterSection=false;
            enterContent();
          }
          if (data.optBoolean("liveGuide")) {
            if (!data.optBoolean("linked") && isChannel()) {
              release();
              showPage();
              return;
            }
            if (isChannel()) showGuide();
            else if (!previewPending && data.optJSONObject("preview") != null && !state.optBoolean("manual"))
              play(data.optJSONObject("preview"), true);
          }
        });
  }

  void draw() {
    page.removeAllViews();
    pictures.getQueue().clear();
    fills.clear();
    actions.clear();
    highlight = null;
    clock = null;
    pinText = null;
    scrolling = group(page);
    fixed = group(page);
    int shift = view.optInt("shift");
    JSONArray nodes = view.optJSONArray("nodes");
    for (int i = 0; i < nodes.length(); i++) {
      JSONArray n = nodes.optJSONArray(i);
      int x = n.optInt(1), y = n.optInt(2), w = n.optInt(3), h = n.optInt(4);
      String value = n.optString(5);
      FrameLayout target =
          (shift == 210 && x >= 438 && y >= 200 || shift == 216 && y >= 855) ? scrolling : fixed;
      switch (n.optString(0)) {
        case "box":
          View bg = box(target, x, y, w, h, value);
          if (value.equals("25252D") || value.equals("370E1B")) {
            bg.setTag(value);
            fills.put(x + "_" + y, bg);
          }
          break;
        case "image":
          image(target, x, y, w, h, value);
          break;
        case "label":
          TextView txt =
              label(
                  target,
                  x,
                  y,
                  w,
                  h,
                  value,
                  n.optInt(6),
                  n.optString(7),
                  n.optString(8),
                  n.optString(9));
          if (value.equals("@clock")) {
            clock = txt;
            clock.setText(
                android.text.format.DateFormat.format("HH:mm", System.currentTimeMillis()));
          }
          if (value.equals("@pin")) {
            pinText = txt;
            mask();
          }
          break;
      }
    }
    JSONArray buttons = view.optJSONArray("controls");
    for (int i = 0; i < buttons.length(); i++) {
      JSONObject a = buttons.optJSONObject(i);
      actions.put(a.optString("id"), a);
    }
    if (!actions.containsKey(focus)) focus = view.optString("focus");
    outline();
  }

  void outline() {
    if (!actions.containsKey(focus)) return;
    JSONArray b = actions.get(focus).optJSONArray("box");
    int x = b.optInt(0), y = b.optInt(1), w = b.optInt(2), h = b.optInt(3);
    int shift = view.optInt("shift");
    int move =
        focus.startsWith("post") || focus.equals("all") || focus.startsWith("rec") ? shift : 0;
    scrolling.setTranslationY(-move);
    if (shift == 210) scrolling.setClipBounds(new Rect(423, 191 + move, 1820, 1080 + move));
    if (shift == 216) fixed.setClipBounds(move > 0 ? new Rect(0, 0, 1920, 623) : null);
    if (highlight != null) highlight.setBackgroundColor(color((String) highlight.getTag()));
    highlight = fills.get(x + "_" + y);
    if (highlight != null && !focus.startsWith("nav")) highlight.setBackgroundColor(0xffd60836);
    frame.setLayoutParams(params(x - 9, y - 9 - move, w + 18, h + 18));
    if (!focus.startsWith("nav") && !focus.startsWith("tool")) last = focus;
    schedulePreload(actions.get(focus));
  }

  void schedulePreload(JSONObject control) {
    ui.removeCallbacks(firePreload);
    if (token.isEmpty() || control == null) return;
    JSONObject act = control.optJSONObject("action");
    if (act == null) return;
    String op = act.optString("op");
    String item = "";
    String kind = "vod";
    int ep = 1;
    if ("play".equals(op)) {
      item = act.optString("item");
      String stream = act.optString("stream");
      if (!stream.isEmpty()) kind = stream;
      ep = Math.max(1, act.optInt("episode", 1));
    } else if ("go".equals(op)) {
      JSONObject dest = act.optJSONObject("state");
      if (dest == null) return;
      String pageId = dest.optString("page");
      if (!"0401".equals(pageId) && !"0502".equals(pageId)) return;
      item = dest.optString("item");
      ep = Math.max(1, dest.optInt("episode", 1));
    } else {
      return;
    }
    if (item.isEmpty()) return;
    pendingPreload = obj("kind", kind, "item", item, "episode", ep, "access", privateAccess, "hevc", hevcSupported);
    ui.postDelayed(firePreload, 200);
  }

  void navigate(JSONObject next, String op) {
    changingSection=false;
    enterSection=false;
    if (op.equals("home")) stack.clear();
    if (op.equals("go")) {
      if (stack.size() >= 24) stack.removeFirst();
      stack.addLast(new Entry(state, focus));
    }
    state = next;
    last = "";
    focus = "";
    load();
  }

  void back() {
    changingSection=false;
    enterSection=false;
    if(channels!=null)channels.pending=-1;
    if (linking) {
      linking = false;
      pair.setVisibility(View.GONE);
      generation++;
      load();
      return;
    }
    if (busy) {
      tuneEpoch++;
      previewPending = false;
      generation++;
      busy = false;
      if (browsing && isChannel()) { showGuide(); return; }
      if (view == null) finish();
      else if (!stack.isEmpty()) back();
      return;
    }
    if (overlay && stack.size() == videoDepth) {
      resumeVideo();
      return;
    }
    if (isChannel() && !overlay && !browsing) {
      showGuide();
      put(state,"origin","0201");
      focus="";
      load();
      return;
    }
    if (player != null && !overlay && !browsing) {
      stopVideo();
      return;
    }
    if(state.optString("page").equals("0201") && !focus.startsWith("nav") && actions.containsKey("nav1")){
      focus="nav1";
      outline();
      return;
    }
    if (!stack.isEmpty()) {
      Entry e = stack.removeLast();
      state = e.state;
      focus = e.focus;
      last = "";
      load();
    } else if (!state.optString("page").equals("0202")) navigate(obj("page", "0202"), "home");
    else if (actions.containsKey("nav0") && !focus.equals("nav0")) {
      focus = "nav0";
      outline();
    } else finish();
  }

  void mask() {
    if (pinText != null)
      pinText.setText("●●●●".substring(0, pin.length()) + "––––".substring(pin.length()));
  }

  void execute(JSONObject act) {
    String op = act.optString("op"), value = act.optString("value");
    switch (op) {
      case "back":
        back();
        break;
      case "link":
        link();
        break;
      case "logout":
        busy = true;
        request(
            "devices/logout",
            obj(),
            r -> {
              busy = false;
              if (r.optInt("_status") == 200 || r.optInt("_status") == 401) expired();
              else toast("Sin conexión. Vuelve a intentarlo.");
            });
        break;
      case "pin":
        if (value.equals("Listo")) {
          change(act.optString("kind"), pin);
          pin = "";
        } else if (value.equals("Borrar")) pin = pin.substring(0, Math.max(0, pin.length() - 1));
        else if (pin.length() < 4) pin += value;
        mask();
        break;
      case "edit":
        String q = state.optString("q");
        if (value.equals("clear")) q = "";
        else if (value.equals("erase")) q = q.substring(0, Math.max(0, q.length() - 1));
        else if (q.length() < 36) q += value;
        put(state, "q", q);
        put(state, "offset", 0);
        load();
        break;
      case "resume":
        if (player != null) resumeVideo();
        else back();
        break;
      case "track":
        if (player != null) {
          int type = act.optString("kind").equals("audio") ? C.TRACK_TYPE_AUDIO : C.TRACK_TYPE_TEXT;
          tracks.select(player, type, act.optInt("index"));
          resumeVideo();
        }
        break;
      case "play":
        play(act);
        break;
      case "change":
        change(act.optString("kind"), value);
        break;
      case "cache":
        cache.evictAll();
        navigate(obj("page", "0818"), "replace");
        break;
      default:
        JSONObject next = act.optJSONObject("state");
        if (next == null) return;
        if (focus.startsWith("nav")
            && next.optString("page").equals(state.optString("page"))
            && actions.containsKey(last)) {
          focus = last;
          outline();
        } else navigate(next, op);
    }
  }

  void change(String kind, String value) {
    int epoch = ++generation;
    busy = true;
    request(
        "tv/change",
        obj("kind", kind, "value", value, "item", state.optString("item")),
        r -> {
          if (epoch != generation) return;
          busy = false;
          if (r.optInt("_status") == 401) {
            expired();
            return;
          }
          if (r.optInt("_status") != 200) {
            toast(r.optString("detail", "No se pudo guardar"));
            return;
          }
          toast(r.optString("message"));
          if (kind.equals("unlock") && !r.optString("access").isEmpty()) {
            privateAccess = r.optString("access");
            navigate(obj("page", "1201"), "replace");
          } else if (Arrays.asList("pin", "unlock", "clear", "read").contains(kind)) back();
          else load();
        });
  }

  void clearSession() {
    lockPrivate();
    token = "";
    DeviceSession.clear(this);
  }

  void expired() {
    clearSession();
    if (player != null) release();
    overlay = false;
    linking = false;
    busy = false;
    showPage();
    navigate(obj("page", "0202"), "home");
    toast("Sesión cerrada");
  }

  void link() {
    linking = true;
    int g = ++generation;
    pair.removeAllViews();
    pair.setVisibility(View.VISIBLE);
    box(pair, 0, 0, 1920, 1080, "09090BCE");
    box(pair, 480, 120, 960, 840, "19191E");
    box(pair, 480, 120, 960, 6, "D60836");
    label(pair, 537, 180, 846, 72, "Vincular Android TV", 48, "FAFAFC", "Sora-Bold", "center");
    label(
        pair,
        546,
        267,
        828,
        105,
        "Abre Mi cuenta en Xstream y escanea el QR. Autoriza este televisor desde tu celular.",
        30,
        "CBCBD3",
        "DMSans-Medium",
        "center");
    label(
        pair,
        546,
        835,
        828,
        60,
        "Atrás para cancelar   ·   OK para renovar",
        27,
        "FAFAFC",
        "DMSans-SemiBold",
        "center");
    request(
        "roku-links?platform=android-tv",
        obj(),
        r -> {
          if (g != generation || !linking) return;
          if (!r.has("code")) {
            toast("No se pudo crear el código. Vuelve a intentarlo.");
            return;
          }
          String route = "roku-links/" + r.optString("code");
          image(pair, 751, 387, 418, 418, "/api/v1/" + route + "/qr.png");
          poll(g, route, r.optString("claim"));
        });
  }

  void poll(int g, String route, String claim) {
    ui.postDelayed(
        () -> {
          if (g != generation || !linking) return;
          request(
              route + "/poll",
              obj("claim", claim),
              r -> {
                if (g != generation || !linking) return;
                if (r.optString("state").equals("linked")) {
                  token = r.optString("token");
                  DeviceSession.save(this, token);
                  linking = false;
                  pair.setVisibility(View.GONE);
                  load();
                  toast("Android TV vinculado");
                  screens.open("profiles");
                } else if (r.optInt("_status") == 410 || r.optInt("_status") == 403) {
                  pair.removeAllViews();
                  linking = false;
                  toast("El código venció. Pulsa OK para generar otro.");
                } else poll(g, route, claim);
              });
        },
        4000);
  }

  void applyPreferences() {
    if (player == null || prefs.length() != 6) return;
    String[] languages = {"es", "en", "pt"};
    player.setTrackSelectionParameters(
        player
            .getTrackSelectionParameters()
            .buildUpon()
            .setPreferredAudioLanguage(screens.audioLanguage(languages[prefs.charAt(0) - '0']))
            .setPreferredTextLanguage(languages[prefs.charAt(2) - '0'])
            .setTrackTypeDisabled(C.TRACK_TYPE_TEXT, prefs.charAt(1) == '1')
            .build());
    if (video.getSubtitleView() != null) {
      video
          .getSubtitleView()
          .setFractionalTextSize(new float[] {.045f, .054f, .036f}[prefs.charAt(3) - '0']);
      video
          .getSubtitleView()
          .setStyle(
              new androidx.media3.ui.CaptionStyleCompat(
                  prefs.charAt(4) == '1' ? 0xffffca62 : Color.WHITE,
                  prefs.charAt(4) == '2' ? Color.BLACK : Color.TRANSPARENT,
                  Color.TRANSPARENT,
                  androidx.media3.ui.CaptionStyleCompat.EDGE_TYPE_OUTLINE,
                  Color.BLACK,
                  null));
    }
  }

  void hidePage() {
    page.setVisibility(View.INVISIBLE);
    frame.setVisibility(View.INVISIBLE);
    canvas.setBackgroundColor(Color.TRANSPARENT);
    video.requestFocus();
  }

  void showPage() {
    page.setVisibility(View.VISIBLE);
    frame.setVisibility(View.VISIBLE);
    canvas.setBackgroundColor(0xff09090b);
  }

  void resumeVideo() {
    restore();
    if (isChannel()) { fullChannel(); return; }
    hidePage();
    player.play();
  }

  boolean isChannel() {
    return player != null && playing != null && playing.optBoolean("guide");
  }

  void showGuide() {
    browsing = true;
    hideBanner.run();
    showPage();
    canvas.setBackgroundColor(Color.TRANSPARENT);
    JSONArray window = view.optJSONArray("window");
    if (window == null) return;
    float scale = canvas.getScaleX();
    video.setLayoutParams(params(
        Math.round(canvas.getTranslationX()+window.optInt(0)*scale),
        Math.round(canvas.getTranslationY()+window.optInt(1)*scale),
        Math.round(window.optInt(2)*scale), Math.round(window.optInt(3)*scale)));
    video.hideController();
  }

  void fullChannel() {
    browsing = false;
    video.setLayoutParams(new FrameLayout.LayoutParams(-1,-1));
    hidePage();
    player.play();
    liveBanner.removeAllViews();
    box(liveBanner,0,824,1920,256,"09090BED");
    box(liveBanner,118,861,146,48,"D60836");
    label(liveBanner,118,861,146,48,"EN VIVO",24,"FAFAFC","DMSans-Bold","center");
    label(liveBanner,300,846,1370,76,playing.optInt("number")+"   "+playing.optString("name"),
        40,"FAFAFC","Sora-Bold","left");
    label(liveBanner,1600,854,190,56,android.text.format.DateFormat.format("HH:mm", System.currentTimeMillis()).toString(),
        32,"FAFAFC","DMSans-Bold","right");
    image(liveBanner,118,949,42,42,"television-simple");
    label(liveBanner,182,940,1510,62,"↑ ↓   Cambiar canal       OK   Guía       Menú   Opciones y ayuda       Atrás   Volver",
        28,"FAFAFC","DMSans-Medium","left");
    liveBanner.setVisibility(View.VISIBLE);
    ui.removeCallbacks(hideBanner);
    ui.postDelayed(hideBanner,5000);
  }

  void play(JSONObject action) { play(action,false); }

  void play(JSONObject action, boolean preview) {
    if (token.isEmpty()) {
      link();
      return;
    }
    if (isChannel() && playing.optString("item").equals(action.optString("item"))) {
      fullChannel();
      return;
    }
    if (!preview && action.optBoolean("guide")) hideBanner.run();
    if (player != null && !isChannel()) {
      report();
      restore();
      release();
    }
    int epoch = ++tuneEpoch;
    previewPending = preview;
    if (!preview) busy = true;
    String stream = action.optString("stream");
    boolean live = "live".equals(stream);
    playStartMs = SystemClock.elapsedRealtime();
    firstFrameSent = false;
    triedFallback = false;
    fallbackPath = "";
    nextEpPreloaded = false;
    request("events", obj("name", "play_request"), r -> {});
    toast(live ? "Conectando con el canal…" : "Preparando vídeo HD…");
    String route = stream.isEmpty() ? "playback/" : "tv/playback/" + stream + "/";
    request(
        route + action.optString("item"),
        stream.isEmpty() ? obj("episode", action.optInt("episode", 1), "quality", "720", "hevc", hevcSupported)
                         : obj("access", privateAccess, "hevc", hevcSupported),
        r -> {
          if (epoch != tuneEpoch) return;
          previewPending = false;
          if (!preview) busy = false;
          if("concurrency_limit".equals(r.optString("code"))||"screen_limit".equals(r.optString("code"))){
            if(channels!=null && browsing)channels.paint();
            screens.open("limit");return;
          }
          if (r.optInt("_status") == 403 && !stream.isEmpty()) {
            leavePrivate();
            toast("Vuelve a verificar el PIN");
            return;
          }
          if (r.optInt("_status") == 401 || r.optInt("_status") == 403) {
            clearSession();
            link();
            return;
          }
          String hevcPath = r.optString("hls");
          String h264Path = r.optString("hlsH264");
          boolean useHevc = hevcSupported && "hevc".equals(r.optString("codec")) && hevcPath.startsWith("/api/v1/media/");
          String path = useHevc ? hevcPath : h264Path;
          fallbackPath = useHevc && h264Path.matches("/hls_h264/[A-Za-z0-9_-]{43}\\.m3u8") ? h264Path : "";
          if (!(path.matches("/hls_h264/[A-Za-z0-9_-]{43}\\.m3u8") || path.matches("/api/v1/media/[A-Za-z0-9_-]{43}/master\\.m3u8"))) {
            if (action.optBoolean("guide")) put(state,"manual",true);
            if(channels!=null && browsing)channels.paint();
            toast(live ? "Canal temporalmente no disponible" : "No se pudo iniciar el vídeo.");
            return;
          }
          if (player != null) release();
          playing = action;
          startupMs=-1;
          activeCodec=useHevc?"HEVC":"H.264";
          video.setUseController(!action.optBoolean("guide"));
          OkHttpDataSource.Factory http =
              new OkHttpDataSource.Factory(mediaHttp)
                  .setDefaultRequestProperties(
                      Collections.singletonMap("Authorization", "Bearer " + token));
          DefaultLoadControl loadControl =
              new DefaultLoadControl.Builder()
                  .setBufferDurationsMs(15000, 30000, live ? 600 : 500, 1500)
                  .setPrioritizeTimeOverSizeThresholds(true)
                  .build();
          player =
              new ExoPlayer.Builder(this)
                  .setLoadControl(loadControl)
                  .setMediaSourceFactory(new HlsMediaSource.Factory(http).setAllowChunklessPreparation(true))
                  .build();
          player.addListener(
              new Player.Listener() {
                public void onRenderedFirstFrame() {
                  if (!firstFrameSent) {
                    firstFrameSent = true;
                    int startup = (int) Math.max(0L, Math.min(180000L, SystemClock.elapsedRealtime() - playStartMs));
                    startupMs=startup;
                    request("events", obj("name", "first_frame", "startup_ms", startup), ignored -> {});
                  }
                }

                public void onPlayerError(PlaybackException e) {
                  if (!fallbackPath.isEmpty() && !triedFallback && player != null) {
                    triedFallback = true;
                    activeCodec="H.264";
                    firstFrameSent = false;
                    MediaItem fb = MediaItem.fromUri(HOST + fallbackPath);
                    if (live) player.setMediaItem(fb);
                    else player.setMediaItem(fb, action.optLong("start", 0) * 1000L);
                    player.prepare();
                    player.play();
                    return;
                  }
                  request("events", obj("name", "play_error"), ignored -> {});
                  stopVideo();
                  toast("Error de reproducción. Intenta de nuevo.");
                }

                public void onPlaybackStateChanged(int s) {
                  if (s == Player.STATE_ENDED) {
                    if (firstFrameSent) request("events", obj("name", "play_end"), ignored -> {});
                    stopVideo();
                  }
                }
              });
          video.setPlayer(player);
          video.setVisibility(View.VISIBLE);
          if (preview) showGuide();
          else if (isChannel()) fullChannel();
          else hidePage();
          applyPreferences();
          MediaItem media = MediaItem.fromUri(HOST + path);
          if (live) player.setMediaItem(media);
          else player.setMediaItem(media, action.optLong("start", 0) * 1000L);
          player.prepare();
          player.play();
        });
  }

  void report() {
    if (player == null || playing == null || playing.has("stream") || player.getDuration() <= 0 || token.isEmpty()) return;
    long dur = player.getDuration();
    long pos = player.getCurrentPosition();
    if (!nextEpPreloaded && dur > 30_000L && dur - pos <= 90_000L) {
      nextEpPreloaded = true;
      request("tv/preload", obj("kind", "vod", "item", playing.optString("item"), "episode", playing.optInt("episode", 1) + 1, "hevc", hevcSupported), r -> {});
    }
    request(
        "tv/change",
        obj(
            "kind",
            "progress",
            "item",
            playing.optString("item"),
            "episode",
            playing.optInt("episode", 1),
            "position",
            pos / 1000,
            "duration",
            dur / 1000),
        r -> {});
  }

  void restore() {
    if (!overlay) return;
    overlay = false;
    while (stack.size() > videoDepth) stack.removeLast();
    state = beforeVideo.state;
    focus = beforeVideo.focus;
  }

  void release() {
    tuneEpoch++;
    previewPending = false;
    browsing = false;
    if (firstFrameSent && !token.isEmpty()) {
      request("events", obj("name", "play_end"), ignored -> {});
    }
    firstFrameSent = false;
    hideBanner.run();
    video.setLayoutParams(new FrameLayout.LayoutParams(-1,-1));
    video.setPlayer(null);
    video.setVisibility(View.GONE);
    if (player != null) player.release();
    player = null;
    playing = null;
  }

  void stopVideo() {
    if (isChannel() && !overlay) put(state,"manual",true);
    report();
    restore();
    release();
    showPage();
    if ("0901".equals(state.optString("page"))) back();
    else load();
  }

  void enterContent(){
    String target=actions.containsKey(last)?last:view.optString("focus");
    if(target.startsWith("nav"))return;
    focus=target;
    outline();
  }

  boolean followRail(String next){
    if(!next.startsWith("nav")||!actions.containsKey(next))return false;
    JSONObject act=actions.get(next).optJSONObject("action");
    JSONObject dest=act.optJSONObject("state");
    if(dest==null || act.optString("op").equals("go") || dest.optString("page").equals(state.optString("page")))return false;
    if("home".equals(act.optString("op")))stack.clear();
    focus=next;
    last="";
    state=dest;
    changingSection=true;
    enterSection=false;
    outline();
    load();
    return true;
  }

  void videoOptions(){
    player.pause();
    beforeVideo=new Entry(state,focus);
    videoDepth=stack.size();
    overlay=true;
    page.setVisibility(View.VISIBLE);
    frame.setVisibility(View.VISIBLE);
    navigate(obj("page",playing.has("stream")?"0409":"0408","item",playing.optString("item"),
        "episode",playing.optInt("episode"),"offset",(playing.optInt("episode")-1)/9*9),"replace");
  }

  @Override
  public boolean dispatchKeyEvent(KeyEvent event) {
    int code = event.getKeyCode();
    boolean ok = code == 23 || code == 66 || code == 160;
    if (event.getAction() == KeyEvent.ACTION_UP) {
      if (player != null && !overlay && !browsing) return super.dispatchKeyEvent(event);
      return true;
    }
    if (event.getAction() != KeyEvent.ACTION_DOWN) return super.dispatchKeyEvent(event);
    if (event.getRepeatCount() > 0 && (ok || code == 4 || code == 82)) return true;
    if(screens!=null && screens.visible()){screens.key(code,ok);return true;}
    if (code == 4) {
      back();
      return true;
    }
    if (linking) {
      if (ok) link();
      return true;
    }
    if(busy && changingSection && focus.startsWith("nav") && actions.containsKey(focus)){
      if(code==19||code==20){
        String next=actions.get(focus).optJSONObject("edges").optString(code==19?"up":"down");
        if(!followRail(next)&&actions.containsKey(next)){focus=next;outline();}
      }else if(code==22||ok)enterSection=true;
      return true;
    }
    if (busy) return true;
    if (isChannel() && !overlay && !browsing && code != 82) {
      if(code==19||code==20||code==166||code==167){
        if(channels!=null)channels.move(code==19||code==166?1:-1,true);
      } else if (ok || code == 21) {
        browsing = true;
        hideBanner.run();
        boolean home=state.optString("page").equals("0201");
        if(home)navigate(obj("page","0302","origin","0201"),"go");
        else {
          showGuide();
          if(!view.optBoolean("liveGuide"))load();
          else if(channels!=null)channels.paint();
        }
      } else fullChannel();
      return true;
    }
    if (player != null && !overlay && !browsing) {
      hideBanner.run();
      if (code == 82 || code == 20) {
        if(code==82)screens.open("player");
        else videoOptions();
        return true;
      }
      return super.dispatchKeyEvent(event);
    }
    if (failed && ok) {
      load();
      return true;
    }
    if (code == 82) {
      JSONObject selected = actions.get(focus);
      if (selected != null && selected.has("favorite")) {
        execute(selected.optJSONObject("favorite"));
        return true;
      }
      if (overlay) { resumeVideo(); return true; }
      if (!privateAccess.isEmpty()) { leavePrivate(); return true; }
      screens.open("menu");
      return true;
    }
    JSONObject control = actions.get(focus);
    if (control == null) return true;
    JSONObject act = control.optJSONObject("action");
    if (ok) {
      if(focus.equals("tool3")){screens.open("menu");return true;}
      if(focus.startsWith("nav") && act.optJSONObject("state")!=null &&
          state.optString("page").equals(act.optJSONObject("state").optString("page"))){enterContent();return true;}
      execute(act);
      return true;
    }
    if (code == 85 || code == 126) {
      JSONObject dest = act.optJSONObject("state");
      if (dest != null
          && dest.has("item")
          && (dest.optString("page").equals("0401") || dest.optString("page").equals("0502")))
        play(obj("item", dest.optString("item"), "episode", 1));
      else if (act.optString("op").equals("play")) play(act);
      return true;
    }
    String dir =
        code == 19 ? "up" : code == 20 ? "down" : code == 21 ? "left" : code == 22 ? "right" : "";
    if (dir.isEmpty()) return super.dispatchKeyEvent(event);
    if(channels!=null && focus.startsWith("channel") && code==22){
      screens.open("issue");return true;
    }
    if(channels!=null && focus.startsWith("channel") && (code==19||code==20)){
      channels.move(code==20?1:-1,false);return true;
    }
    String next = control.optJSONObject("edges").optString(dir);
    if(focus.startsWith("nav")&&(code==19||code==20)&&followRail(next))return true;
    if ("@ok".equals(next)&&focus.startsWith("nav")&&act.optJSONObject("state")!=null&&
        state.optString("page").equals(act.optJSONObject("state").optString("page")))enterContent();
    else if ("@ok".equals(next)) execute(act);
    else {
      if ("@last".equals(next)) next = actions.containsKey(last) ? last : view.optString("focus");
      if (actions.containsKey(next)) focus = next;
      outline();
    }
    return true;
  }

  @Override
  protected void onStart() {
    super.onStart();
    ui.post(pulse);
    if (isChannel() && !overlay) player.play();
  }

  @Override
  protected void onStop() {
    ui.removeCallbacks(pulse);
    if (!privateAccess.isEmpty()) leavePrivate();
    if (player != null) {
      report();
      player.pause();
    }
    super.onStop();
  }

  @Override
  protected void onDestroy() {
    generation++;
    tuneEpoch++;
    ui.removeCallbacksAndMessages(null);
    release();
    io.shutdownNow();
    pictures.shutdownNow();
    if (apiHttp != null) {
      apiHttp.dispatcher().executorService().shutdownNow();
      apiHttp.connectionPool().evictAll();
    }
    if (httpCache != null) {
      try {
        httpCache.close();
      } catch (IOException ignored) {
      }
    }
    super.onDestroy();
  }
}
