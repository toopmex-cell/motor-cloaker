import os
import subprocess
import shutil
from fastapi import FastAPI, File, UploadFile, BackgroundTasks
from fastapi.responses import FileResponse, JSONResponse
from fastapi.middleware.cors import CORSMiddleware
import tempfile
import uuid
import imageio_ffmpeg
import logging

# Configuração de Logs
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

app = FastAPI(title="Cloakify SaaS API - Production Ready")

# CORS Liberado para o seu domínio da Vercel
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"], 
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

def get_ffmpeg_path():
    try:
        # No Render, ele tenta usar o ffmpeg do sistema se disponível, senão o do imageio
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return "ffmpeg"

def blindar_video(input_path: str, output_path: str):
    ffmpeg_cmd = get_ffmpeg_path()
    
    # Filtro otimizado para SaaS (Equilíbrio entre Segurança Extrema e Performance)
    # Removido 'lenscorrection' que é o vilão da RAM no Render
    filter_complex = (
        "aformat=channel_layouts=stereo,"
        "pan=stereo|c0=c0|c1=-1*c1," 
        "channelsplit=channel_layout=stereo[l][r];"
        "[r]adelay=3|3[r_del];" 
        "[l][r_del]join=inputs=2:channel_layout=stereo[stereo_out];"
        "anoisesrc=c=pink:r=44100:a=0.003[noise];" 
        "sine=f=19000:sample_rate=44100[ultra];" 
        "[ultra]volume=0.05[ultra_v];"
        "[stereo_out]chorus=0.5:0.9:50:0.4:0.25:2[mod_out];" 
        "[mod_out][noise][ultra_v]amix=inputs=3:duration=first[a_final];"
        
        "[0:v]noise=alls=3:allf=u,rgbashift=rh=1:bv=1,unsharp=3:3:1.0:3:3:0.0,eq=contrast=1.03:saturation=1.05[v_final]"
    )
    
    unique_hash = uuid.uuid4().hex
    cmd = [
        ffmpeg_cmd, "-y", "-i", input_path,
        "-filter_complex", filter_complex,
        "-map", "[v_final]", "-map", "[a_final]",
        "-map_metadata", "-1",
        "-metadata", f"comment={unique_hash}",
        "-c:v", "libx264", "-preset", "ultrafast", "-crf", "30", # CRF 30 reduz o uso de CPU/RAM
        "-c:a", "aac", "-b:a", "96k", # Bitrate menor para processar mais rápido
        "-shortest",
        output_path
    ]
    
    try:
        # Timeout de 2 minutos para evitar processos zumbis
        subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True, timeout=120)
    except subprocess.TimeoutExpired:
        logger.error("ERRO: Timeout no Render.")
        raise Exception("Vídeo muito longo para o servidor gratuito. Tente um vídeo de até 1 minuto ou faça upgrade do servidor.")
    except subprocess.CalledProcessError as e:
        logger.error(f"ERRO FFmpeg: {e.stderr.decode()}")
        raise Exception("Erro no processamento. Formato de vídeo não suportado.")

@app.post("/api/cloak-media")
async def processar_media_endpoint(background_tasks: BackgroundTasks, file: UploadFile = File(...)):
    logger.info(f"[*] Novo pedido de blindagem: {file.filename}")
    temp_dir = tempfile.mkdtemp()
    input_path = os.path.join(temp_dir, file.filename)
    
    ext = file.filename.split('.')[-1].lower()
    is_video = ext in ['mp4', 'mov', 'avi', 'webm', 'mkv']
    
    output_filename = f"blindado_{uuid.uuid4().hex[:8]}.{ext if not is_video else 'mp4'}"
    output_path = os.path.join(temp_dir, output_filename)
    
    try:
        with open(input_path, "wb") as buffer:
            shutil.copyfileobj(file.file, buffer)
            
        if is_video:
            blindar_video(input_path, output_path)
            media_type = "video/mp4"
        else:
            # Imagens são leves, raramente dão erro
            vf = "noise=alls=5:allf=u,unsharp=3:3:1.0:3:3:0.0,eq=contrast=1.03:saturation=1.1"
            subprocess.run([get_ffmpeg_path(), "-y", "-i", input_path, "-vf", vf, output_path], check=True)
            media_type = f"image/{ext if ext != 'jpg' else 'jpeg'}"
        
        def cleanup():
            shutil.rmtree(temp_dir, ignore_errors=True)
            logger.info(f"[*] Cache limpo para: {file.filename}")
            
        background_tasks.add_task(cleanup)
        return FileResponse(path=output_path, filename=output_filename, media_type=media_type)

    except Exception as e:
        shutil.rmtree(temp_dir, ignore_errors=True)
        logger.error(f"FALHA: {str(e)}")
        return JSONResponse(status_code=500, content={"error": str(e)})

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="0.0.0.0", port=int(os.environ.get("PORT", 8000)))
