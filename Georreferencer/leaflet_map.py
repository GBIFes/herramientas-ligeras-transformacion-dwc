# -*- coding: utf-8 -*-
"""Visor Leaflet: compara coordenadas originales y georreferenciadas."""
import html
import json
import os
import sys
import tempfile
import webbrowser
from tkinter import messagebox


def build_leaflet_html(records, title="Mapa de Coordenadas GBIF.ES"):
    safe_title = html.escape(title)
    records_json = json.dumps(records, ensure_ascii=False, default=str).replace("</", "<\\/")
    return f'''<!DOCTYPE html>
<html lang="es"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{safe_title}</title>
<link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css">
<style>
html,body{{height:100%;margin:0;font:14px "Segoe UI",Arial,sans-serif}}#header{{min-height:42px;background:#244b68;color:white;padding:8px 14px;display:flex;align-items:center;justify-content:space-between;gap:12px}}#header h1{{font-size:16px;margin:0}}#status{{font-size:12px}}#map{{height:calc(100% - 58px);width:100%}}.legend{{background:white;padding:9px 12px;border-radius:5px;line-height:1.8;box-shadow:0 1px 5px #777}}.dot{{display:inline-block;width:11px;height:11px;border-radius:50%;margin-right:6px}}.popup table{{border-collapse:collapse}}.popup td{{padding:2px 5px;vertical-align:top}}.popup td:first-child{{font-weight:600;color:#444}}
</style></head><body>
<div id="header"><h1>{safe_title}</h1><div id="status">Preparando mapa…</div></div><div id="map"></div>
<script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"></script>
<script>
const RECORDS={records_json};
const statusEl=document.getElementById('status');
if(typeof L==='undefined'){{statusEl.textContent='ERROR: no se pudo cargar Leaflet. Compruebe conexión y acceso a unpkg.com.';document.getElementById('map').innerHTML='<div style="padding:20px;color:#a00">No se ha podido cargar la biblioteca Leaflet desde su CDN. Compruebe la conexión a Internet o el bloqueo de unpkg.com.</div>';throw new Error('Leaflet CDN no disponible');}}
const map=L.map('map');
const base=L.tileLayer('https://{{s}}.tile.openstreetmap.org/{{z}}/{{x}}/{{y}}.png',{{maxZoom:19,attribution:'© OpenStreetMap contributors'}}).addTo(map);
const originals=L.layerGroup().addTo(map), newer=L.layerGroup().addTo(map), uncertainty=L.layerGroup().addTo(map), polygons=L.layerGroup().addTo(map);
const bounds=[];
const esc=v=>String(v===null||v===undefined?'':v).replace(/[&<>"']/g,c=>({{'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}}[c]));
function valid(lat,lon){{return Number.isFinite(Number(lat))&&Number.isFinite(Number(lon))&&Math.abs(Number(lat))<=90&&Math.abs(Number(lon))<=180;}}
function popup(rec,kind,lat,lon,unc){{
 let rows=[['Registro',rec.id||'(sin identificador)'],['Serie',kind],['Latitud',Number(lat).toFixed(7)],['Longitud',Number(lon).toFixed(7)],['Incertidumbre',unc!==null&&unc!==''&&unc!==undefined?Number(unc).toLocaleString('es-ES')+' m':'No informada'],['Nivel coincidente',rec.match_level||''],['Topónimo',rec.match_name||''],['Fuente',rec.sources||''],['Protocolo',rec.protocol||'']];
 const extra=rec.attributes||{{}}; Object.entries(extra).forEach(([k,v])=>{{if(v!==''&&v!==null&&v!==undefined)rows.push([k,v]);}});
 return '<div class="popup"><b>'+esc(rec.id||'Registro sin ID')+'</b><table>'+rows.map(r=>'<tr><td>'+esc(r[0])+'</td><td>'+esc(r[1])+'</td></tr>').join('')+'</table></div>';
}}
RECORDS.forEach((r,i)=>{{
 const id=r.id||('fila '+(i+1));
 if(valid(r.original_lat,r.original_lon)){{let p=[Number(r.original_lat),Number(r.original_lon)];bounds.push(p);let mk=L.circleMarker(p,{{radius:8,color:'#164e9b',weight:2,fillColor:'#3b82f6',fillOpacity:.95}}).bindPopup(popup(r,'ORIGINAL',p[0],p[1],r.original_uncertainty_m));mk.addTo(originals);mk.bindTooltip(esc(id)+' · original');if(Number(r.original_uncertainty_m)>0)L.circle(p,{{radius:Number(r.original_uncertainty_m),color:'#2563eb',weight:1,dashArray:'4 4',fillOpacity:.06}}).addTo(uncertainty);}}
 if(valid(r.new_lat,r.new_lon)){{let p=[Number(r.new_lat),Number(r.new_lon)];bounds.push(p);let mk=L.circleMarker(p,{{radius:8,color:'#991b1b',weight:2,fillColor:'#ef4444',fillOpacity:.95}}).bindPopup(popup(r,'NUEVA / GEORREFERENCIADA',p[0],p[1],r.new_uncertainty_m));mk.addTo(newer);mk.bindTooltip(esc(id)+' · nueva');if(Number(r.new_uncertainty_m)>0)L.circle(p,{{radius:Number(r.new_uncertainty_m),color:'#dc2626',weight:1,dashArray:'4 4',fillOpacity:.07}}).addTo(uncertainty);}}
 if(Array.isArray(r.polygon)&&r.polygon.length>=3){{L.polygon(r.polygon,{{color:'#7c3aed',weight:2,dashArray:'5 4',fillOpacity:.08}}).bindPopup('<b>Polígono · '+esc(id)+'</b><br>'+esc(r.match_name||r.protocol||'')).addTo(polygons);r.polygon.forEach(p=>bounds.push(p));}}
}});
if(bounds.length){{if(bounds.length===1)map.setView(bounds[0],13);else map.fitBounds(bounds,{{padding:[35,35],maxZoom:14}});}}else map.setView([40.4168,-3.7038],6);
L.control.layers({{'OpenStreetMap':base}},{{'Coordenadas originales (azul)':originals,'Coordenadas nuevas (rojo)':newer,'Incertidumbres (metros)':uncertainty,'Polígonos (violeta)':polygons}},{{collapsed:false}}).addTo(map);
const legend=L.control({{position:'bottomleft'}});legend.onAdd=()=>{{let d=L.DomUtil.create('div','legend');d.innerHTML='<b>Series</b><br><span class="dot" style="background:#3b82f6"></span>Original<br><span class="dot" style="background:#ef4444"></span>Nueva / georreferenciada<br><span class="dot" style="background:#7c3aed"></span>Polígono';return d;}};legend.addTo(map);
statusEl.textContent='Registros: '+RECORDS.length+' · originales: '+originals.getLayers().length+' · nuevas: '+newer.getLayers().length;
</script></body></html>'''


def open_leaflet_popup(records, title="Mapa de Coordenadas GBIF.ES"):
    if not records:
        messagebox.showwarning("Sin datos", "No hay registros para mostrar en Leaflet.")
        return
    tmp = tempfile.NamedTemporaryFile(delete=False, suffix=".html", prefix="gbif_leaflet_", mode="w", encoding="utf-8")
    tmp.write(build_leaflet_html(records, title=title))
    tmp.close()
    try:
        if sys.platform.startswith("win") and hasattr(os, "startfile"):
            os.startfile(tmp.name)
        else:
            webbrowser.open("file://" + tmp.name)
    except Exception as exc:
        messagebox.showerror("Leaflet", f"No se pudo abrir el mapa: {exc}\n\nArchivo: {tmp.name}")
