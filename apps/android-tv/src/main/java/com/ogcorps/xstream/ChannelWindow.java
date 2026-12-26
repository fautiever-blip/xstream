package com.ogcorps.xstream;

import android.widget.FrameLayout;
import android.view.View;
import java.util.*;
import org.json.*;
import static com.ogcorps.xstream.TvActivity.*;

// Keep the page supplied by tv/view for the player, rail and filters. Only the
// visible channel rows move. Fetch adjacent 9-row blocks for the same filter.
final class ChannelWindow {
  final TvActivity tv;
  final Map<Integer, JSONObject> rows = new HashMap<>();
  final Set<Integer> loading = new HashSet<>();
  final boolean home, search;
  final int size, x, y, step, width;
  final FrameLayout layer;
  int total, first, pending = -1, pendingFirst;
  int paintedFirst = -1;
  boolean tunePending;
  String left;

  ChannelWindow(TvActivity tv) {
    this.tv = tv;
    String page = tv.state.optString("page");
    home = page.equals("0201");
    search = page.equals("0303");
    size = home ? 7 : 9;
    x = home ? 1410 : search ? 1034 : 438;
    y = home ? 210 : 142;
    step = home ? 88 : 86;
    width = home ? 400 : 566;
    layer = tv.group(tv.fixed);
    JSONObject prev = tv.actions.get("prev");
    first = prev == null ? 0 : prev.optJSONObject("action").optJSONObject("state").optInt("offset") + size;
    left = tv.actions.get("channel0").optJSONObject("edges").optString("left");
    accept(tv.view,first);
    if (home) fetch(first);
    else ready();
  }

  void accept(JSONObject view,int start) {
    JSONArray controls = view.optJSONArray("controls"), nodes = view.optJSONArray("nodes");
    if(controls==null || nodes==null)return;
    boolean small = "0201".equals(view.optString("page"));
    int origin = small ? 1410 : search ? 1034 : 438;
    int top = small ? 210 : 142, stride = small ? 88 : 86;
    for(int i=0;i<nodes.length();i++){
      JSONArray n=nodes.optJSONArray(i);
      if(!small && n.optString(0).equals("label") && n.optInt(1)==origin+414 && n.optInt(2)==40)
        total=n.optInt(5);
    }
    for(int i=0;i<controls.length();i++){
      JSONObject b=controls.optJSONObject(i);
      if(!b.optString("id").matches("channel[0-8]"))continue;
      int index=b.optString("id").charAt(7)-'0';
      JSONObject entry=obj("action",b.optJSONObject("action"),"favorite",b.optJSONObject("favorite"));
      int rowY=top+index*stride;
      for(int k=0;k<nodes.length();k++){
        JSONArray n=nodes.optJSONArray(k);
        if(n.optInt(2)<rowY || n.optInt(2)>=rowY+stride)continue;
        int dx=n.optInt(1)-origin;
        if(n.optString(0).equals("label") && dx==9)put(entry,"number",n.optString(5));
        if(n.optString(0).equals("label") && dx==154)put(entry,"name",n.optString(5));
        if(n.optString(0).equals("image") && dx==75)put(entry,"logo",n.optString(5));
        if(n.optString(5).equals("star-active") && dx>300)put(entry,"star",true);
      }
      rows.put(start+index,entry);
    }
  }

  void fetch(int index){
    final int offset=index/9*9;
    if(!loading.add(offset))return;
    JSONObject body=obj("client",6,"page",search?"0303":"0302","offset",offset,
        "origin","0302","hevc",tv.hevcSupported,"item",home?"":tv.state.optString("item"),
        "q",search?tv.state.optString("q"):"");
    tv.request("tv/view",body,data->{
      if(tv.channels!=this)return;
      loading.remove(offset);
      accept(data,offset);
      if(!rows.containsKey(index)||total<=0){
        if(pending!=-1){pending=-1;tv.toast("No se pudo cargar la guía. Intenta de nuevo.");}
        return;
      }
      ready();
    });
  }

  int wrap(int i){return Math.floorMod(i,total);}
  int slot(){
    return tv.focus.startsWith("channel") ? Integer.parseInt(tv.focus.substring(7)) : 0;
  }
  void ready(){
    if(total<=0)return;
    if(pending>=0){finishMove();return;}
    if((!tv.isChannel()||tv.browsing) && paintedFirst!=first)paint();
    prime();
  }
  void prime(){
    for(int index:new int[]{wrap(first-1),wrap(first+size)}){
      if(!rows.containsKey(index))fetch(index);
    }
  }
  void move(int direction,boolean tune){
    if(total<=0){if(loading.isEmpty())fetch(first);return;}
    int pos=wrap(first+slot());
    if(pending>=0)pos=pending;
    else if(tune && tv.playing!=null){
      for(Map.Entry<Integer,JSONObject> e:rows.entrySet()){
        if(tv.playing.optString("item").equals(e.getValue().optJSONObject("action").optString("item"))){
          pos=e.getKey();break;
        }
      }
    }
    pending=wrap(pos+direction);
    tunePending=tune;
    pendingFirst=first;
    if(total<=size) pendingFirst=0;
    else if(wrap(pending-first)>=size) pendingFirst=direction>0 ? wrap(pending-size+1) : pending;
    finishMove();
  }
  void finishMove(){
    if(pending<0)return;
    for(int i=0;i<Math.min(size,total);i++){
      int index=wrap(pendingFirst+i);
      if(!rows.containsKey(index)){fetch(index);return;}
    }
    int index=pending;
    pending=-1;
    first=pendingFirst;
    tv.focus="channel"+wrap(index-first);
    if(tunePending){
      tv.play(rows.get(index).optJSONObject("action"));
    } else if(paintedFirst==first)tv.outline();
    else paint();
    prime();
    if(rows.size()>72)rows.keySet().removeIf(n->wrap(n-first)>25 && wrap(first-n)>25);
  }
  void paint(){
    layer.removeAllViews();
    paintedFirst=first;
    tv.box(layer,x,y-8,width,home?731:865,"101016");
    String tuned=tv.playing==null?"":tv.playing.optString("item");
    for(int i=0;i<Math.min(size,total);i++){
      JSONObject row=rows.get(wrap(first+i));
      if(row==null){paintedFirst=-1;continue;}
      int yy=y+i*step;
      JSONObject action=row.optJSONObject("action");
      boolean active=!tuned.isEmpty() && tuned.equals(action.optString("item"));
      String color=active?"370E1B":"25252D";
      View bg=tv.box(layer,x,yy,width,step-11,color);
      bg.setTag(color);
      tv.fills.put(x+"_"+yy,bg);
      if(active)tv.box(layer,x,yy,6,step-11,"D60836");
      tv.label(layer,x+9,yy,61,step-11,row.optString("number"),21,"B6B6C1","DMSans-Bold","center");
      tv.image(layer,x+75,yy+11,65,52,row.optString("logo","broadcast"));
      tv.label(layer,x+154,yy,width-192,step-11,row.optString("name"),home?23:27,"FAFAFC","DMSans-Bold","left");
      if(row.optBoolean("star"))tv.image(layer,x+width-35,yy+24,27,27,"star-active");
      String id="channel"+i;
      tv.actions.put(id,obj("id",id,"action",action,"favorite",row.optJSONObject("favorite"),
          "edges",obj("left",left),"box",new JSONArray(Arrays.asList(x,yy,width,step-11))));
    }
    tv.label(layer,x,home?856:927,width,60,"↑ ↓   Canales    OK   Ver    →   Reportar",21,"B6B6C1","DMSans-Medium","center");
    tv.outline();
  }
}
