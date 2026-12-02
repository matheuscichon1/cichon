"""Rotas de revisão de XMLs de NF-e, NFC-e e NFS-e."""

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile

from app.dependencies import require_current_user
from app.models import BatchReviewReport
from app.samples import SAMPLES
from app.storage import save_batch_report
from app.validators import review_batch

MAX_FILE_BYTES = 10 * 1024 * 1024  # 10 MB por arquivo

router = APIRouter(prefix="/api/review", tags=["Revisão Fiscal"])


@router.post("", response_model=BatchReviewReport)
async def review_uploaded_xmls(
    files: list[UploadFile] = File(..., description="Um ou mais arquivos XML de NF-e, NFC-e ou NFS-e"),
    xsd: UploadFile | None = File(default=None, description="Arquivo XSD opcional para validação de schema"),
    user_id: int = Depends(require_current_user),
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

    report = review_batch(loaded_files, xsd_bytes=xsd_bytes)
    save_batch_report(user_id, report)
    return report


@router.post("/sample/{sample_id}", response_model=BatchReviewReport)
def review_sample(
    sample_id: str,
    user_id: int = Depends(require_current_user),
) -> BatchReviewReport:
    """Executa a revisão usando um dos XMLs de exemplo embutidos."""
    if sample_id == "todos":
        batch = [(name, xml.encode("utf-8")) for name, xml in SAMPLES.values()]
        report = review_batch(batch)
        save_batch_report(user_id, report)
        return report

    aliases = {"nfe": "nfe_erros", "nfse": "nfse_erros"}
    sample_id = aliases.get(sample_id, sample_id)
    sample = SAMPLES.get(sample_id)
    if sample is None:
        raise HTTPException(status_code=404, detail="Exemplo não encontrado.")

    filename, xml = sample
    report = review_batch([(filename, xml.encode("utf-8"))])
    save_batch_report(user_id, report)
    return report
