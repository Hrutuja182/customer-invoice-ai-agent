from fastapi import FastAPI, File, HTTPException, UploadFile

from app.extraction.pdf_extractor import extract_invoice_data
from app.validation.invoice_validator import validate_invoice

app = FastAPI(title="Customer Invoice AI Agent API")


@app.get("/")
def home():
    return {
        "message": "Customer Invoice AI Agent API is running"
    }


@app.get("/api/health")
def health():
    return {"status": "ok"}


@app.post("/api/upload")
async def upload_invoice(file: UploadFile = File(...)):

    if not file.filename or not file.filename.lower().endswith(".pdf"):
        raise HTTPException(
            status_code=400,
            detail="Please upload a PDF file."
        )

    content = await file.read()

    if not content.startswith(b"%PDF-"):
        raise HTTPException(
            status_code=400,
            detail="Invalid PDF file."
        )

    try:
        extraction = extract_invoice_data(content)

        validation = validate_invoice(
            extraction["extracted_data"]
        )

        return {
            "filename": file.filename,
            "size_bytes": len(content),
            "page_count": extraction["page_count"],
            "extracted_data": extraction["extracted_data"],
            "preview_image": extraction["preview_image"],
            "validation": validation
        }

    except ValueError as exc:
        raise HTTPException(
            status_code=422,
            detail=str(exc)
        )

    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=f"Invoice processing failed: {str(exc)}"
        )