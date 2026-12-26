package com.ogcorps.xstream;

import android.app.AlertDialog;
import android.content.Intent;
import android.content.SharedPreferences;
import android.graphics.drawable.GradientDrawable;
import android.net.Uri;
import android.os.SystemClock;
import android.text.InputFilter;
import android.view.View;
import android.widget.EditText;
import android.widget.FrameLayout;
import androidx.media3.common.util.UnstableApi;
import java.util.*;
import okhttp3.Request;
import okhttp3.Response;
import org.json.JSONArray;
import org.json.JSONObject;
import static com.ogcorps.xstream.TvActivity.*;

@UnstableApi
final class ViewerScreens {
  final TvActivity tv;
  final FrameLayout root;
  final SharedPreferences prefs;
  final ArrayList<String> profiles=new ArrayList<>();
  final String[] genres={"Acción","Comedia","Drama","Anime","Familia","Documentales"};
  final ArrayList<String> lines=new ArrayList<>();
  final Deque<String> trail=new ArrayDeque<>();
  String screen="",latency="",report="",version="0.7.1";
  int index,editing,diagnosticId;
  final String[] issues={"No carga","Audio/Subtítulos desfasados","Mala calidad","Episodio incorrecto"};

  ViewerScreens(TvActivity activity){
    tv=activity;
    prefs=tv.getSharedPreferences("viewer",0);
    try {
      JSONArray names=new JSONArray(prefs.getString("profiles","[]"));
      for(int i=0;i<names.length();i++)profiles.add(names.getString(i));
      version=tv.getPackageManager().getPackageInfo(tv.getPackageName(),0).versionName;
    } catch(Exception ignored){}
    if(profiles.isEmpty())profiles.add("Mi perfil");
    root=tv.group(tv.canvas);
    root.setVisibility(View.GONE);
  }
  boolean visible(){return root.getVisibility()==View.VISIBLE;}
  void open(String id){
    if(visible())trail.push(screen);
    screen=id;
    index=0;
    root.setVisibility(View.VISIBLE);
    if(id.equals("diagnostic"))test();
    draw();
  }
  void close(){
    trail.clear();
    screen="";
    root.setVisibility(View.GONE);
    root.removeAllViews();
  }
  void back(){
    if(trail.isEmpty())close();
    else {screen=trail.pop();index=0;draw();}
  }
  String current(){return prefs.getString("active",profiles.get(0));}
  String key(String k){return current()+"."+k;}
  String audioLanguage(String fallback){
    switch(prefs.getInt(key("language"),-1)){
      case 0:return "es";
      case 1:return "en";
      case 2:return null;
      default:return fallback;
    }
  }
  void text(String s,int x,int y,int w,int h,int size,boolean heading){
    tv.label(root,x,y,w,h,s,size,heading?"FAFAFC":"B6B6C1",heading?"Sora-SemiBold":"DMSans-Medium","left");
  }
  void card(int x,int y,int w,int h,String color,boolean focused){
    View v=tv.box(root,x,y,w,h,color);
    GradientDrawable bg=new GradientDrawable();
    bg.setCornerRadius(15);
    bg.setColor(tv.color(color));
    if(focused)bg.setStroke(5,0xfffafafc);
    v.setBackground(bg);
  }
  void draw(){
    root.removeAllViews();
    lines.clear();
    tv.box(root,0,0,1920,1080,"09090B");
    tv.image(root,110,84,260,66,"logo");
    String title="",subtitle="",icon="user-circle";
    switch(screen){
      case "profiles":
      case "manage":
        boolean manage=screen.equals("manage");
        title=manage?"Administrar perfiles":"¿Quién está viendo?";
        subtitle="Perfiles locales de este televisor. Selecciona con las flechas y pulsa OK.";
        for(String name:profiles)lines.add((current().equals(name)?"●   ":"")+name);
        if(profiles.size()<5)lines.add("+   Añadir perfil");
        lines.add(manage?"Listo":"Administrar perfiles");
        break;
      case "edit":
        title=profiles.get(editing);
        subtitle="Los cambios solo se guardan en este televisor.";
        lines.add("Cambiar nombre");
        if(profiles.size()>1)lines.add("Eliminar perfil");
        break;
      case "delete":
        title="¿Eliminar perfil?";
        subtitle=profiles.get(editing);
        Collections.addAll(lines,"Cancelar","Eliminar de este televisor");break;
      case "menu":
        title=current();subtitle="Tu espacio en Xstream · Android TV";
        Collections.addAll(lines,"Mi cuenta","Cambiar perfil","Preferencias de bienvenida","Comprobar conexión",
          "Actualización y mantenimiento","Límite de pantallas · Vista previa","Recuperar contraseña");
        if(tv.state.has("item")||tv.focus.startsWith("channel")||tv.isChannel())lines.add("Reportar problema");
        break;
      case "welcome":
        title="¿Qué te gusta ver?";subtitle="Paso 1 de 3 · Selecciona tus géneros favoritos.";icon="film-slate";
        for(String genre:genres)lines.add((prefs.getBoolean(key(genre),false)?"✓   ":"")+genre);
        lines.add("Continuar");break;
      case "language":
        title="Idioma preferido";subtitle="Paso 2 de 3 · Elige una pista de audio para tu perfil.";icon="monitor-play";
        Collections.addAll(lines,"Español","Inglés","Original");break;
      case "pair":
        title="Vincula tu TV";subtitle="Paso 3 de 3 · Escanea el código desde Xstream en tu celular.";icon="devices";
        if(tv.token.isEmpty())Collections.addAll(lines,"Mostrar código QR","Más tarde");
        else lines.add("TV vinculada · Ir a Inicio");
        break;
      case "diagnostic":
        title="Comprobar conexión";icon="devices";
        subtitle="Servidor de recursos · "+latency+"\nCódec compatible · "+(tv.hevcSupported?"HEVC":"H.264")+"\nAndroid TV · "+version;
        Collections.addAll(lines,"Repetir prueba","Enviar diagnóstico · Simulación");break;
      case "status":
        title="Estado de la app";subtitle="Android TV · "+version+" · Vistas previas";icon="gear";
        Collections.addAll(lines,"Actualización recomendada","Actualización obligatoria","Mantenimiento");break;
      case "recommended":
      case "required":
        title=screen.equals("required")?"Actualiza para continuar":"Nueva versión disponible";
        subtitle="Vista previa · Android TV "+version+"\nDescarga desde ogcorps.com/x.apk";icon="gear";
        lines.add("Abrir descarga");
        if(screen.equals("recommended"))lines.add("Más tarde");
        break;
      case "maintenance":
        title="Volvemos pronto";subtitle="Vista previa · Mantenimiento en curso. Inténtalo de nuevo en unos minutos.";icon="gear";
        lines.add("Reintentar");break;
      case "limit":
        title="Límite de pantallas alcanzado";subtitle="Vista previa · Elige qué reproducción desconectar para ver aquí.";icon="devices";
        Collections.addAll(lines,"Desconectar Roku · Sala","Desconectar PWA · Portátil","Mejorar plan");break;
      case "recover":
        title="Recuperar contraseña";icon="shield-check";
        subtitle="Prueba de acceso con usuario@example.com. Para usar el celular, abre ogcorps.com/#/recuperar.";
        Collections.addAll(lines,"Simular envío del código","Volver");break;
      case "otp":
        title="Verifica tu correo";icon="shield-check";
        subtitle="Código de prueba · 123456\nNo se ha enviado ningún correo.";
        Collections.addAll(lines,"Ingresar código","Reenviar código");break;
      case "reset":
        title="Correo verificado";icon="shield-check";
        subtitle="Simula el cambio de contraseña para usuario@example.com. Tu contraseña real seguirá igual.";
        Collections.addAll(lines,"Simular cambio","Cancelar");break;
      case "recovered":
        title="Prueba completada";icon="check";
        subtitle="Tu contraseña real sigue igual. Puedes volver al menú.";
        lines.add("Listo");break;
      case "player":
        title=tv.playing.optString("name","Reproducción");subtitle="Opciones de reproducción";icon="monitor-play";
        Collections.addAll(lines,"Audio y opciones","Reportar problema","Comprobar conexión","Continuar viendo");break;
      case "issue":
        title="Reportar problema";subtitle="Soporte y calidad · Simulación\n"+context();icon="chat-text";
        Collections.addAll(lines,issues);break;
      case "receipt":
        title="Reporte preparado";subtitle=report+"\nSolo se simuló el envío.";icon="check";lines.add("Listo");break;
    }
    tv.image(root,115,282,78,78,icon);
    tv.box(root,115,398,92,6,"D60836");
    text(title,110,427,745,172,55,true);
    text(subtitle,115,613,738,235,30,false);
    int top=540-lines.size()*51;
    for(int i=0;i<lines.size();i++){
      int y=top+i*102;
      card(929,y,870,86,i==index?"370E1B":"19191E",i==index);
      if(i==index)tv.box(root,940,y+20,6,46,"FF365D");
      boolean profile=(screen.equals("profiles")||screen.equals("manage"))&&i<profiles.size();
      if(profile)tv.image(root,964,y+13,60,60,"avatar");
      text(lines.get(i),profile?1047:969,y,profile?722:799,86,29,true);
    }
    text("↑ ↓   Elegir        OK   Confirmar        Atrás   Volver",115,952,1500,62,25,false);
  }
  String context(){
    JSONObject selected=tv.actions.get(tv.focus);
    JSONObject item=tv.player==null||tv.playing==null?tv.state:tv.playing;
    if(tv.focus.startsWith("channel")&&(tv.browsing||!tv.isChannel())&&selected!=null)
      item=selected.optJSONObject("action");
    boolean playing=tv.player!=null && tv.playing!=null && item.optString("item").equals(tv.playing.optString("item"));
    return "ID "+item.optString("item","—")+("live".equals(item.optString("stream"))?" · En vivo":" · Episodio "+item.optInt("episode",1))+"\n"+
      (playing && !tv.activeCodec.isEmpty()?tv.activeCodec:"Códec sin detectar")+" · "+
      (playing&&tv.startupMs>=0?tv.startupMs+" ms":"Sin tiempo de inicio");
  }
  void test(){
    latency="Midiendo…";
    int ticket=++diagnosticId;
    tv.io.execute(()->{
      long start=SystemClock.elapsedRealtime();
      String result="Sin respuesta";
      try(Response r=tv.apiHttp.newCall(new Request.Builder().url(HOST+"/logo.svg").header("Cache-Control","no-cache").build()).execute()){
        if(r.isSuccessful())result=(SystemClock.elapsedRealtime()-start)+" ms";
      }catch(Exception ignored){}
      String value=result;
      tv.ui.post(()->{if(ticket==diagnosticId){latency=value;if(screen.equals("diagnostic"))draw();}});
    });
  }
  void saveNames(){
    prefs.edit().putString("profiles",new JSONArray(profiles).toString()).apply();
  }
  void updateProfile(String oldName,String newName){
    if(oldName.equals(newName))return;
    SharedPreferences.Editor editor=prefs.edit();
    ArrayList<String> fields=new ArrayList<>(java.util.Arrays.asList(genres));
    fields.add("ready");
    fields.add("language");
    for(String field:fields){
      String oldKey=oldName+"."+field;
      if(!prefs.contains(oldKey))continue;
      editor.remove(oldKey);
      if(newName==null)continue;
      String newKey=newName+"."+field;
      if(field.equals("language"))editor.putInt(newKey,prefs.getInt(oldKey,-1));
      else editor.putBoolean(newKey,prefs.getBoolean(oldKey,false));
    }
    editor.apply();
  }
  void verifyCode(){
    EditText input=new EditText(tv);
    input.setInputType(android.text.InputType.TYPE_CLASS_NUMBER);
    input.setFilters(new InputFilter[]{new InputFilter.LengthFilter(6)});
    AlertDialog dialog=new AlertDialog.Builder(tv,android.R.style.Theme_Material_Dialog_Alert)
      .setView(input).setTitle("Código de prueba · 123456").setNegativeButton("Cancelar",null)
      .setPositiveButton("Verificar",null).create();
    dialog.show();
    dialog.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener(v->{
      if(!"123456".contentEquals(input.getText())){input.setError("Código incorrecto");return;}
      dialog.dismiss();open("reset");
    });
  }
  void nameDialog(int pos){
    EditText input=new EditText(tv);
    input.setSingleLine(true);
    input.setFilters(new InputFilter[]{new InputFilter.LengthFilter(22)});
    if(pos>=0)input.setText(profiles.get(pos));
    AlertDialog dialog=new AlertDialog.Builder(tv,android.R.style.Theme_Material_Dialog_Alert)
      .setView(input).setTitle("Nombre del perfil").setNegativeButton("Cancelar",null)
      .setPositiveButton("Guardar",null).create();
    dialog.show();
    dialog.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener(v->{
      String name=input.getText().toString().trim();
      if(name.isEmpty()||(profiles.contains(name)&&profiles.indexOf(name)!=pos)){input.setError("Elige otro nombre");return;}
      if(pos<0)profiles.add(name);
      else{
        String old=profiles.get(pos);
        updateProfile(old,name);
        if(current().equals(old))prefs.edit().putString("active",name).apply();
        profiles.set(pos,name);
      }
      saveNames();dialog.dismiss();
      if(pos>=0)back();else draw();
    });
  }
  void key(int code,boolean ok){
    if(code==4){back();return;}
    if(!ok){
      int delta=code==19||code==21?-1:code==20||code==22?1:0;
      if(delta!=0){index=Math.floorMod(index+delta,lines.size());draw();}
      return;
    }
    switch(screen){
      case "profiles":
      case "manage":
        if(index<profiles.size()){
          if(screen.equals("manage")){editing=index;open("edit");return;}
          boolean first=!prefs.getBoolean(profiles.get(index)+".ready",false);
          prefs.edit().putString("active",profiles.get(index)).apply();
          close();
          if(first)open("welcome");
          else tv.toast("Perfil · "+current());
        } else if(index==profiles.size()&&profiles.size()<5)nameDialog(-1);
        else if(screen.equals("manage"))back();else open("manage");
        break;
      case "edit": if(index==0)nameDialog(editing);else open("delete");break;
      case "delete":
        if(index==1){
          String old=profiles.remove(editing);
          updateProfile(old,null);
          if(old.equals(current()))prefs.edit().putString("active",profiles.get(0)).apply();
          saveNames();back();
        }
        back();break;
      case "menu":
        if(index==0){close();tv.navigate(obj("page","0801"),"go");}
        else open(new String[]{"","profiles","welcome","diagnostic","status","limit","recover","issue"}[index]);
        break;
      case "welcome":
        if(index==genres.length)open("language");
        else{String k=key(genres[index]);prefs.edit().putBoolean(k,!prefs.getBoolean(k,false)).apply();draw();}
        break;
      case "language":
        prefs.edit().putInt(key("language"),index).apply();open("pair");break;
      case "pair":
        prefs.edit().putBoolean(key("ready"),true).apply();
        boolean link=index==0&&tv.token.isEmpty();
        close();if(link)tv.link();break;
      case "diagnostic":
        if(index==0){test();draw();}
        else{report="Diagnóstico · "+latency+" · Android TV "+version;open("receipt");}
        break;
      case "status":open(new String[]{"recommended","required","maintenance"}[index]);break;
      case "recover":if(index==0)open("otp");else back();break;
      case "otp":if(index==0)verifyCode();else tv.toast("Código de prueba renovado · 123456");break;
      case "reset":if(index==0)open("recovered");else close();break;
      case "recovered":close();break;
      case "recommended":
      case "required":
        if(index!=0)back();
        else try{tv.startActivity(new Intent(Intent.ACTION_VIEW, Uri.parse(HOST+"/x.apk")));}
        catch(Exception e){tv.toast("Descarga en ogcorps.com/x.apk");}
        break;
      case "limit":
        if(index==2){close();tv.navigate(obj("page","0802"),"go");}
        else{report="Desconexión de ejemplo · "+lines.get(index);open("receipt");}
        break;
      case "player":
        if(index==0){close();tv.videoOptions();}
        else if(index==3)close();
        else open(index==1?"issue":"diagnostic");
        break;
      case "issue":
        report=issues[index]+"\n"+context();open("receipt");break;
      case "receipt":close();break;
      default:back();
    }
  }
}
