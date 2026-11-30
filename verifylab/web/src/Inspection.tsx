import { FileImage, ScanFace, Upload, X } from "lucide-react";
import { useEffect, useId, useState, type FormEvent } from "react";
import { api, message, type CaseDetail } from "./api";

function ImageInput({
  label, description, file, onChange,
}: {
  label: string;
  description: string;
  file: File | null;
  onChange: (value: File | null) => void;
}) {
  const id = useId();
  const [preview, setPreview] = useState("");
  const [error, setError] = useState("");

  useEffect(() => {
    if (!file) {
      setPreview("");
      return;
    }
    const url = URL.createObjectURL(file);
    setPreview(url);
    return () => URL.revokeObjectURL(url);
  }, [file]);

  return (
    <div className="file-field">
      <span className="field-label">{label}</span>
      {file ? (
        <div className="file-preview">
          <img src={preview || undefined} alt={label + " preview"} />
          <div><FileImage size={15} /><span title={file.name}>{file.name}</span></div>
          <button type="button" className="icon-button" aria-label={"Remove " + label} onClick={() => onChange(null)}>
            <X size={17} />
          </button>
        </div>
      ) : (
        <label htmlFor={id} className="drop-area">
          <Upload size={20} />
          <strong>Choose a photo</strong>
          <small>JPEG or PNG, up to 4 MB</small>
        </label>
      )}
      <input
        id={id}
        className="file-input"
        type="file"
        accept="image/jpeg,image/png"
        aria-label={label}
        onChange={(event) => {
          const chosen = event.target.files?.[0];
          event.target.value = "";
          if (!chosen) return;
          if (chosen.size > 4 * 1024 * 1024 || !["image/jpeg", "image/png"].includes(chosen.type)) {
            setError("Choose a JPEG or PNG file up to 4 MB.");
            return;
          }
          setError("");
          onChange(chosen);
        }}
      />
      <small id={id + "-description"}>{description}</small>
      {error && <p className="form-error" role="alert">{error}</p>}
    </div>
  );
}

function encode(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onerror = () => reject(new Error("The photo could not be read."));
    reader.onload = () => resolve(String(reader.result).split(",", 2)[1]);
    reader.readAsDataURL(file);
  });
}

export function Inspection({ onCreated }: { onCreated: (item: CaseDetail) => void }) {
  const [reference, setReference] = useState("");
  const [referenceImage, setReferenceImage] = useState<File | null>(null);
  const [selfie, setSelfie] = useState<File | null>(null);
  const [consent, setConsent] = useState(false);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState("");

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (pending || !referenceImage || !selfie || !consent) return;
    setPending(true);
    setError("");
    try {
      const [reference_image, selfie_image] = await Promise.all([encode(referenceImage), encode(selfie)]);
      const item = await api<CaseDetail>("/cases", {
        method: "POST",
        body: JSON.stringify({ reference: reference.trim(), reference_image, selfie_image }),
      });
      onCreated(item);
    } catch (error) {
      setError(message(error));
    } finally {
      setPending(false);
    }
  }

  return (
    <form className="card inspection-card" onSubmit={submit}>
      <fieldset disabled={pending}>
        <label className="field-label" htmlFor="reference">Case reference</label>
        <input
          id="reference"
          className="text-input reference-input"
          placeholder="e.g. ONB-1050"
          maxLength={64}
          pattern="[a-zA-Z0-9][a-zA-Z0-9 ._\-]{0,63}"
          required
          value={reference}
          onChange={(event) => setReference(event.target.value)}
        />
        <div className="upload-grid">
          <ImageInput label="Reference photo" description="Use an existing photo with a clear view of one face." file={referenceImage} onChange={setReferenceImage} />
          <ImageInput label="Selfie" description="Use a recent, well-lit capture of the same person." file={selfie} onChange={setSelfie} />
        </div>
        <label className="consent">
          <input type="checkbox" checked={consent} onChange={(event) => setConsent(event.target.checked)} />
          I have permission to use both images for this check.
        </label>
        <p className="muted privacy-note">Only the case reference, scores and decision history are saved.</p>
        {error && <p className="form-error" role="alert">{error}</p>}
        <button className="button primary" disabled={!referenceImage || !selfie || !reference.trim() || !consent}>
          <ScanFace size={18} />{pending ? "Running verification…" : "Run verification"}
        </button>
      </fieldset>
    </form>
  );
}
