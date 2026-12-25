from __future__ import annotations

import csv
import io
import json
import math
from typing import Any

from PIL import Image, ImageDraw, ImageFont
from openpyxl import Workbook

from . import plan_drawing
from ..storage import put_bytes


def _rooms(model: dict[str, Any]) -> list[dict[str, Any]]:
    rooms = model.get("rooms")
    if not isinstance(rooms, list) or not rooms:
        raise ValueError("Canonical model contains no rooms")
    return [room for room in rooms if isinstance(room, dict)]


def _bounds(model: dict[str, Any]) -> tuple[float,float,float,float]:
    pts=[p for room in _rooms(model) for p in room.get("floorPolygon",[]) if isinstance(p,list) and len(p)>=2]
    if not pts: return (0,0,1,1)
    xs=[float(p[0]) for p in pts]; ys=[float(p[1]) for p in pts]
    return min(xs),min(ys),max(xs),max(ys)


def _schedule_rows(model: dict[str, Any], schedule: str) -> list[list[Any]]:
    if schedule in {'BOQ_CSV','BOQ_XLSX'}:
        verification=(model.get('metadata') or {}).get('verificationStatus','UNCONFIRMED')
        rows=[['room','item_type','item_id','description','sku','quantity','unit','unit_price','currency','subtotal','quantity_status']]
        for room in _rooms(model):
            polygon=room.get('floorPolygon') or []
            area=0.0
            if len(polygon)>=3:
                area=abs(sum(float(polygon[i][0])*float(polygon[(i+1)%len(polygon)][1])-float(polygon[(i+1)%len(polygon)][0])*float(polygon[i][1]) for i in range(len(polygon)))/2)
            floor_surface=room.get('floorSurface') if isinstance(room.get('floorSurface'),dict) else {}
            floor_material=floor_surface.get('name') or floor_surface.get('color') or room.get('floorMaterial') or room.get('floorId') or 'Floor finish'
            rows.append([room.get('name'),'FLOOR',room.get('id'),floor_material,None,round(area,3),'m2',None,None,None,verification])
            for wall in room.get('walls') or []:
                length=math.dist(wall.get('start',[0,0]),wall.get('end',[0,0])); wall_area=length*float(wall.get('heightM') or room.get('heightM') or 0)
                price=wall.get('costPerM2'); subtotal=round(wall_area*float(price),2) if price is not None else None
                surface=wall.get('surface') if isinstance(wall.get('surface'),dict) else {}
                wall_finish=surface.get('name') or surface.get('color') or wall.get('material')
                rows.append([room.get('name'),'WALL_FINISH',wall.get('id'),wall_finish,wall.get('sku'),round(wall_area,3),'m2',price,wall.get('currency'),subtotal,verification])
            for obj in room.get('objects') or []:
                price=obj.get('price'); rows.append([room.get('name'),'PRODUCT',obj.get('id'),obj.get('name') or obj.get('type'),obj.get('sku'),1,'each',price,obj.get('currency'),price,verification])
        return rows
    if schedule == 'DOOR_WINDOW_SCHEDULE':
        rows=[['room','wall_id','opening_id','type','offset_m','width_m','height_m','sill_m','verification']]
        for room in _rooms(model):
            for wall in room.get('walls') or []:
                for opening in wall.get('openings') or []:
                    rows.append([room.get('name'),wall.get('id'),opening.get('id'),opening.get('type'),opening.get('offsetM'),opening.get('widthM'),opening.get('heightM'),opening.get('sillM',opening.get('bottomM',0)),opening.get('verificationStatus')])
        return rows
    if schedule == 'MATERIAL_SCHEDULE':
        rows=[['room','element_type','element_id','material','area_or_quantity','unit','supplier','sku']]
        for room in _rooms(model):
            for wall in room.get('walls') or []:
                length=math.dist(wall.get('start',[0,0]),wall.get('end',[0,0])); area=length*float(wall.get('heightM') or room.get('heightM') or 0)
                surface=wall.get('surface') if isinstance(wall.get('surface'),dict) else {}
                finish=surface.get('name') or surface.get('color') or wall.get('material')
                rows.append([room.get('name'),'WALL',wall.get('id'),finish,round(area,3),'m2',wall.get('supplier'),wall.get('sku')])
            for obj in room.get('objects') or []:
                rows.append([room.get('name'),'OBJECT',obj.get('id'),obj.get('material'),1,'each',obj.get('supplier'),obj.get('sku')])
        return rows
    rows=[['room','object_id','name','type','catalogue_asset_id','sku','width_m','depth_m','height_m','material','quantity','unit_price','currency']]
    for room in _rooms(model):
        for obj in room.get('objects') or []:
            size=obj.get('size') or obj.get('dimensionsM') or [0,0,0]
            rows.append([room.get('name'),obj.get('id'),obj.get('name'),obj.get('type'),obj.get('catalogueAssetId'),obj.get('sku'),*(list(size)+[0,0,0])[:3],obj.get('material'),1,obj.get('price'),obj.get('currency')])
    return rows


def _csv_bytes(rows: list[list[Any]]) -> bytes:
    stream=io.StringIO(); writer=csv.writer(stream); writer.writerows(rows); return stream.getvalue().encode('utf-8-sig')


def _xlsx_bytes(rows: list[list[Any]]) -> bytes:
    wb=Workbook(); ws=wb.active; ws.title='Schedule'
    for row in rows: ws.append(row)
    ws.freeze_panes='A2'; ws.auto_filter.ref=ws.dimensions
    for col in ws.columns:
        letter=col[0].column_letter; ws.column_dimensions[letter].width=min(42,max(10,max(len(str(cell.value or '')) for cell in col)+2))
    stream=io.BytesIO(); wb.save(stream); return stream.getvalue()


def export_artifact(payload: dict[str, Any]) -> dict[str, Any]:
    model=payload.get('model') if isinstance(payload.get('model'),dict) else {}
    fmt=str(payload.get('format') or 'CANONICAL_JSON').upper()
    output_bucket=str(payload['outputBucket']); output_key=str(payload['outputKey'])
    mime='application/octet-stream'
    if fmt=='CANONICAL_JSON': data=json.dumps(model,indent=2,separators=(',',': ')).encode(); mime='application/json'
    elif fmt=='SVG': data=plan_drawing.svg(model); mime='image/svg+xml'
    elif fmt=='DXF': data=plan_drawing.dxf(model); mime='application/dxf'
    elif fmt in {'CSV','BOQ_CSV','DOOR_WINDOW_SCHEDULE','MATERIAL_SCHEDULE'}: data=_csv_bytes(_schedule_rows(model,fmt)); mime='text/csv'
    elif fmt in {'XLSX','BOQ_XLSX'}: data=_xlsx_bytes(_schedule_rows(model,fmt)); mime='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    elif fmt=='PDF': data=plan_drawing.pdf(model,str(payload.get('title') or 'Floor plan')); mime='application/pdf'
    elif fmt in {'PNG','JPEG'}: data=plan_drawing.raster(model,fmt); mime={'PNG':'image/png','JPEG':'image/jpeg'}[fmt]
    elif fmt=='MEASUREMENT_REPORT':
        rows=[['room','measurement_id','label','value_m','method','tolerance_m','verified','residual_m']]
        for room in _rooms(model):
            residual_by_id={r.get('measurementId'):r for r in room.get('measurementResiduals') or []}
            for m in room.get('measurements') or []:
                residual=residual_by_id.get(m.get('id'),{}); rows.append([room.get('name'),m.get('id'),m.get('label'),m.get('valueM'),m.get('method'),m.get('toleranceM'),m.get('verified'),residual.get('residualM')])
        data=_csv_bytes(rows); mime='text/csv'
    else: raise ValueError(f'Unsupported export format: {fmt}')
    put_bytes(output_bucket,output_key,data,mime)
    return {'outputBucket':output_bucket,'outputKey':output_key,'mimeType':mime,'sizeBytes':len(data),'format':fmt}
