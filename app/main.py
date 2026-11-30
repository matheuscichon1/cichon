"""Aplicação FastAPI e servidor da interface Web do revisor de notas fiscais."""

from pathlib import Path

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.models import BatchReviewReport
from app.samples import SAMPLES
from app.validators import review_batch

BASE_DIR = Path(__file__).resolve().parent
WEB_DIR = BASE_DIR / "web"
STATIC_DIR = WEB_DIR / "static"

MAX_FILE_BYTES = 10 * 1024 * 1024  # 10 MB por arquivo

app = FastAPI(
    title="Revisor Automático de Notas Fiscais",
    description="API e interface Web para revisão estrutural, fiscal e matemática de XMLs de NF-e, NFC-e e NFS-e.",
    version="0.1.0",
)

app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


@app.get("/", include_in_schema=False)
def serve_index() -> FileResponse:
    """Entrega a página principal da aplicação Web."""
    return FileResponse(WEB_DIR / "index.html")


@app.get("/health")
def healthcheck() -> dict[str, str]:
    """Verifica a disponibilidade do serviço."""
    return {"status": "ok"}


@app.post("/api/review", response_model=BatchReviewReport)
async def review_uploaded_xmls(
    files: list[UploadFile] = File(..., description="Um ou mais arquivos XML de NF-e, NFC-e ou NFS-e"),
    xsd: UploadFile | None = File(default=None, description="Arquivo XSD opcional para validação de schema"),
) -> BatchReviewReport:
    """Recebe XMLs via upload multipart e retorna o relatório consolidado de revisão."""
    if not files:
        raise HTTPException(status_code=400, detail="Envie ao menos um arquivo XML.")

    xsd_bytes: bytes | None = None
    if xsd is not None and xsd.filename:
        xsd_bytes = await xsd.read()
        if len(xsd_bytes) > MAX_FILE_BYTES:
            raise HTTPException(status_code=413, detail="Arquivo XSD excede o limite de 10 MB.")
        if not xsd_bytes.strip():
            xsd_bytes = None

    loaded_files: list[tuple[str, bytes]] = []
    for upload in files:
        content = await upload.read()
        if len(content) > MAX_FILE_BYTES:
            raise HTTPException(
                status_code=413,
                detail=f"O arquivo '{upload.filename or 'sem_nome'}' excede o limite de 10 MB.",
            )
        loaded_files.append((upload.filename or "nota.xml", content))

    return review_batch(loaded_files, xsd_bytes=xsd_bytes)


@app.post("/api/review/sample/{sample_id}", response_model=BatchReviewReport)
def review_sample(sample_id: str) -> BatchReviewReport:
    """Executa a revisão usando um dos XMLs de exemplo embutidos."""
    if sample_id == "todos":
        batch = [(name, xml.encode("utf-8")) for name, xml in SAMPLES.values()]
        return review_batch(batch)

    sample = SAMPLES.get(sample_id)
    if sample is None:
        raise HTTPException(status_code=404, detail="Exemplo não encontrado.")

    filename, xml = sample
    return review_batch([(filename, xml.encode("utf-8"))])
