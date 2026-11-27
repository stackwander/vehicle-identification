"use client";

import { Clapperboard, Film, Radio, Upload, X } from "lucide-react";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { DEFAULT_GATE, post, type Gate, type Source, type SourceKind } from "./api";

const options = [
  { kind: "demo", label: "Sample", icon: Clapperboard },
  { kind: "video", label: "MP4 file", icon: Film },
  { kind: "camera", label: "Live camera", icon: Radio },
] as const;

interface Props {
  source: Source | undefined;
  onClose: () => void;
  onApply: () => void;
}

export function SourceDialog({ source, onClose, onApply }: Props) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [kind, setKind] = useState<SourceKind>(source?.kind ?? "demo");
  const [gate, setGate] = useState<Gate>(source?.gate ?? DEFAULT_GATE);
  const [fps, setFps] = useState(source?.analysis_fps ?? 5);
  const [address, setAddress] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    const element = dialog.current;
    element?.showModal();
    return () => element?.close();
  }, []);

  async function apply(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      let upload: { upload_id: string; label: string } | undefined;
      if (kind === "video" && file) {
        if (!/\.mp4$/i.test(file.name) || !file.size || file.size > 1024 ** 3) {
          throw new Error("Choose a nonempty MP4 up to 1 GB.");
        }
        const form = new FormData();
        form.append("file", file);
        upload = await post("upload", form);
      }
      await post("source", { kind, gate, analysis_fps: fps, camera_address: address, ...upload });
      onApply();
    } catch (error) {
      setError(error instanceof Error ? error.message : "Could not apply the source.");
    } finally {
      setBusy(false);
    }
  }

  const isX = gate.axis === "x";
  const needsFile = kind === "video" && source?.kind !== "video" && !file;
  const needsAddress = kind === "camera" && source?.kind !== "camera" && !address.trim();

  return (
    <dialog className="source-dialog" ref={dialog} aria-labelledby="source-heading"
      onCancel={(event) => { event.preventDefault(); if (!busy) onClose(); }}>
      <form onSubmit={apply}>
        <div className="dialog-heading">
          <div>
            <h2 id="source-heading">Video source</h2>
            <p>Choose footage and set the gate crossing direction.</p>
          </div>
          <button className="icon-button" type="button" onClick={onClose} disabled={busy} aria-label="Close settings">
            <X size={19} />
          </button>
        </div>
        <div className="source-options" role="group" aria-label="Source type">
          {options.map(({ kind: option, label, icon: Icon }) => (
            <button key={option} type="button" aria-pressed={kind === option} disabled={busy} onClick={() => {
              setKind(option);
              setError("");
              if (option === "demo" && kind !== "demo") setGate(DEFAULT_GATE);
            }}>
              <Icon size={19} />
              {label}
            </button>
          ))}
        </div>
        {kind === "demo" && <p className="field-note source-note">Built-in 22-second clip with sample visit history.</p>}
        {kind === "video" && (
          <div className="source-field">
            <label className="upload-field">
              <Upload size={19} />
              <span>{file?.name ?? (source?.kind === "video" ? source.name : "Choose an MP4 file")}</span>
              <input type="file" accept="video/mp4,.mp4" onChange={(event) => setFile(event.target.files?.[0] ?? null)}
                aria-label="Choose an MP4 file" disabled={busy} />
            </label>
            <p className="field-note">Up to 1 GB. The file is stored on this computer.</p>
          </div>
        )}
        {kind === "camera" && (
          <label className="source-field">
            Camera address
            <input className="field-input" value={address} onChange={(event) => setAddress(event.target.value)}
              placeholder={source?.kind === "camera" ? "Keep current camera" : "0 or rtsp://192.168.1.10/stream"}
              autoComplete="off" maxLength={2048} disabled={busy} />
            <span className="field-note">Use 0 for your first webcam, or enter an RTSP or HTTP camera URL.</span>
          </label>
        )}
        <div className="gate-settings">
          <h3>Gate crossing</h3>
          <div className="field-row">
            <label>
              Gate line
              <select className="field-input" value={gate.axis} disabled={busy} onChange={(event) =>
                setGate({ ...gate, axis: event.target.value as Gate["axis"] })}>
                <option value="x">Vertical</option>
                <option value="y">Horizontal</option>
              </select>
            </label>
            <label>
              Inbound direction
              <select className="field-input" value={gate.inbound} disabled={busy} onChange={(event) =>
                setGate({ ...gate, inbound: event.target.value as Gate["inbound"] })}>
                <option value="increasing">{isX ? "Left to right" : "Top to bottom"}</option>
                <option value="decreasing">{isX ? "Right to left" : "Bottom to top"}</option>
              </select>
            </label>
          </div>
          <label className="range-field">
            <span>Line position <output>{Math.round(gate.position * 100)}% from {isX ? "left" : "top"}</output></span>
            <input type="range" min={10} max={90} value={Math.round(gate.position * 100)}
              disabled={busy} onChange={(event) => setGate({ ...gate, position: Number(event.target.value) / 100 })} />
          </label>
          <label className="range-field">
            <span>Analysis rate <output>{fps} FPS</output></span>
            <input type="range" min={2} max={12} value={fps} disabled={busy}
              onChange={(event) => setFps(Number(event.target.value))} />
          </label>
        </div>
        {error && <p className="form-error" role="alert">{error}</p>}
        <div className="dialog-actions">
          <button className="button secondary" type="button" onClick={onClose} disabled={busy}>Cancel</button>
          <button className="button primary" type="submit" disabled={busy || needsFile || needsAddress}>
            {busy ? "Applying…" : "Apply source"}
          </button>
        </div>
      </form>
    </dialog>
  );
}
