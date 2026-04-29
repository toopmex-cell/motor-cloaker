import os
import subprocess
import shutil
from fastapi import FastAPI, File, UploadFile, BackgroundTasks
from fastapi.responses import FileResponse
from fastapi.middleware.cors import CORSMiddleware
import tempfile
import sys
import uuid

# Auto-instala dependências
try:
    import imageio_ffmpeg
except ImportError:
    subprocess.check_call([sys.executable, "-m", "pip", "install", "imageio-ffmpeg", "-q"])
    import imageio_ffmpeg

app = FastAPI(title="Cloakify SaaS API", description="API extrema para blindagem de vídeos e IMAGENS")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

def get_ffmpeg_path():
    try:
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return "ffmpeg"

def blindar_video(input_path: str, output_path: str):
    ffmpeg_cmd = get_ffmpeg_path()
    filter_complex = (
        "[0:a]pan=stereo|c0=c0|c1=-1*c1[inv];" 
        "[inv]channelsplit=channel_layout=stereo[l][r];"
        "[r]adelay=3|3[r_del];" 
        "[l][r_del]join=inputs=2:channel_layout=stereo[stereo_out];"
        "anoisesrc=c=pink:r=44100:a=0.005[noise];" 
        "sine=f=19500:sample_rate=44100[ultra];" 
        "[ultra]volume=0.08[ultra_v];"
        "[stereo_out]chorus=0.5:0.9:50|60:0.4|0.32:0.25|0.4:2|2.3,vibrato=f=6:d=0.3[mod_out];" 
        "[mod_out][noise][ultra_v]amix=inputs=3:duration=first:dropout_transition=2[a_final];"
        
        "[0:v]noise=alls=4:allf=t+u,rgbashift=rh=2:bv=2,lenscorrection=cx=0.5:cy=0.5:k1=-0.04:k2=0.04,unsharp=3:3:1.5:3:3:0.0,eq=contrast=1.04:saturation=1.1[v_final]"
    )
    
    unique_hash = uuid.uuid4().hex
    cmd = [
        ffmpeg_cmd, "-y", "-i", input_path,
        "-filter_complex", filter_complex,
        "-map", "[v_final]", "-map", "[a_final]",
        "-map_metadata", "-1", # LIMPEZA TOTAL DE METADADOS (EXIF)
        "-metadata", f"title={unique_hash}", # GERAÇÃO DE HASH MD5 ÚNICA
        "-c:v", "libx264", "-preset", "ultrafast", "-crf", "28", # ULTRAFAST para evitar o Timeout da Render!
        "-c:a", "aac", "-b:a", "128k",
        "-shortest", # FORÇA A PARADA EXATA (EVITA LOOP INFINITO)
        output_path
    ]
    subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True)

def blindar_imagem(input_path: str, output_path: str):
    ffmpeg_cmd = get_ffmpeg_path()
    
    vf_filter = "noise=alls=8:allf=t+u,lenscorrection=cx=0.5:cy=0.5:k1=-0.05:k2=0.05,unsharp=5:5:1.5:5:5:0.0,eq=contrast=1.05:saturation=1.15"
    unique_hash = uuid.uuid4().hex
    
    cmd = [
        ffmpeg_cmd, "-y", "-i", input_path,
        "-vf", vf_filter,
        "-map_metadata", "-1", # LIMPEZA TOTAL DE METADADOS
        "-metadata", f"title={unique_hash}", # MUTAÇÃO DE HASH
        output_path
    ]
    subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True)

@app.post("/api/cloak-media")
async def processar_media_endpoint(background_tasks: BackgroundTasks, file: UploadFile = File(...)):
    temp_dir = tempfile.mkdtemp()
    input_path = os.path.join(temp_dir, file.filename)
    
    # Verifica o tipo do arquivo pela extensão
    ext = file.filename.split('.')[-1].lower()
    is_video = ext in ['mp4', 'mov', 'avi', 'webm', 'mkv']
    
    prefix = "blindado_vid_" if is_video else "blindado_img_"
    output_filename = f"{prefix}{file.filename}"
    output_path = os.path.join(temp_dir, output_filename)
    
    with open(input_path, "wb") as buffer:
        shutil.copyfileobj(file.file, buffer)
        
    if is_video:
        blindar_video(input_path, output_path)
        media_type = "video/mp4"
    else:
        blindar_imagem(input_path, output_path)
        media_type = "image/jpeg" if ext in ['jpg', 'jpeg'] else "image/png"
    
    def cleanup():
        shutil.rmtree(temp_dir, ignore_errors=True)
        
    background_tasks.add_task(cleanup)
    
    return FileResponse(path=output_path, filename=output_filename, media_type=media_type)

if __name__ == "__main__":
    import uvicorn
    print("[*] Iniciando Servidor API Extrema do SaaS (Audio + Video + Imagem)...")
    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)
