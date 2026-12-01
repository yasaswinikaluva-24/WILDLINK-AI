import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  AlertTriangle,
  Camera,
  CheckCircle2,
  FileImage,
  Loader2,
  ShieldAlert,
  UploadCloud,
} from "lucide-react";

import { wildlinkApi } from "../api/client";
import { DataProvenanceBadge, RiskBadge } from "../components/common/Badge";
import {
  DisclaimerBanner,
  EmptyState,
  ErrorBanner,
} from "../components/common/StateNotice";
import { formatDateTime, formatPercent, formatSpeciesName } from "../utils/formatters";

export function DetectionLabPage({ onHealthUpdate, registerRefresh }) {
  const fileInputRef = useRef(null);
  const [cameras, setCameras] = useState([]);
  const [roadSegments, setRoadSegments] = useState([]);
  const [history, setHistory] = useState([]);
  const [historyError, setHistoryError] = useState(null);

  const [selectedFile, setSelectedFile] = useState(null);
  const [previewUrl, setPreviewUrl] = useState(null);
  const [isDragging, setIsDragging] = useState(false);

  const [cameraId, setCameraId] = useState("");
  const [roadSegmentId, setRoadSegmentId] = useState("");
  const [confidenceThreshold, setConfidenceThreshold] = useState("0.35");
  const [weatherCondition, setWeatherCondition] = useState("");
  const [timeOfDay, setTimeOfDay] = useState("");
  const [visibilityMeters, setVisibilityMeters] = useState("");
  const [trafficVolume, setTrafficVolume] = useState("");
  const [notes, setNotes] = useState("");
  const [reportedBy, setReportedBy] = useState("");

  const [uploading, setUploading] = useState(false);
  const [uploadError, setUploadError] = useState(null);
  const [result, setResult] = useState(null);
  const [showFaceBoxes, setShowFaceBoxes] = useState(true);
  const [speciesCatalogue, setSpeciesCatalogue] = useState(null);
  const [speciesContinent, setSpeciesContinent] = useState("");
  const [speciesSearch, setSpeciesSearch] = useState("");

  const loadReferenceAndHistory = useCallback(async () => {
    setHistoryError(null);
    try {
      const [health, cams, segs, dets, catalogue] = await Promise.all([
        wildlinkApi.getHealth(),
        wildlinkApi.getCameras(),
        wildlinkApi.getRoadSegments(),
        wildlinkApi.getDetections({ limit: 10 }),
        wildlinkApi
          .getSpeciesCatalogue?.({
            continent_code: speciesContinent || undefined,
            search: speciesSearch.trim() || undefined,
          })
          .catch(() => null),
      ]);
      onHealthUpdate?.(health);
      setCameras(cams || []);
      setRoadSegments(segs || []);
      setHistory(dets?.items || []);
      setSpeciesCatalogue(catalogue || null);
    } catch (err) {
      onHealthUpdate?.(null);
      setHistoryError(err?.message || "Failed to load camera stations and detection history.");
    }
  }, [onHealthUpdate, speciesContinent, speciesSearch]);

  useEffect(() => {
    loadReferenceAndHistory();
  }, [loadReferenceAndHistory]);

  useEffect(() => {
    registerRefresh?.(loadReferenceAndHistory);
  }, [registerRefresh, loadReferenceAndHistory]);

  useEffect(() => {
    return () => {
      if (previewUrl) URL.revokeObjectURL(previewUrl);
    };
  }, [previewUrl]);

  const handleFileSelected = (file) => {
    if (!file) return;
    setUploadError(null);
    setResult(null);

    const allowedExtensions = [".jpg", ".jpeg", ".png", ".webp"];
    const lowerName = (file.name || "").toLowerCase();
    const hasAllowedExt = allowedExtensions.some((ext) => lowerName.endsWith(ext));
    if (!hasAllowedExt) {
      setSelectedFile(null);
      setUploadError(
        "Unsupported file extension. Please select a .jpg, .jpeg, .png, or .webp image."
      );
      return;
    }
    if (file.size > 10 * 1024 * 1024) {
      setSelectedFile(null);
      setUploadError("Selected image exceeds the 10 MB upload limit.");
      return;
    }

    if (previewUrl) URL.revokeObjectURL(previewUrl);
    setSelectedFile(file);
    setPreviewUrl(URL.createObjectURL(file));
  };

  const handleDrop = (event) => {
    event.preventDefault();
    setIsDragging(false);
    const droppedFile = event.dataTransfer?.files?.[0];
    if (droppedFile) handleFileSelected(droppedFile);
  };

  const handleCameraChange = (value) => {
    setCameraId(value);
    if (value) {
      const cam = cameras.find((c) => String(c.id) === value);
      if (cam) setRoadSegmentId(String(cam.road_segment_id));
    }
  };

  const handleSubmit = async (event) => {
    event.preventDefault();
    if (!selectedFile) {
      setUploadError("Select or drop an image (.jpg, .jpeg, .png, .webp) before running detection.");
      return;
    }

    setUploading(true);
    setUploadError(null);

    try {
      const formData = new FormData();
      formData.append("file", selectedFile);
      if (cameraId) formData.append("camera_id", cameraId);
      if (roadSegmentId) formData.append("road_segment_id", roadSegmentId);
      if (confidenceThreshold) formData.append("confidence_threshold", confidenceThreshold);
      if (weatherCondition) formData.append("weather_condition", weatherCondition);
      if (timeOfDay) formData.append("time_of_day", timeOfDay);
      if (visibilityMeters) formData.append("visibility_meters", visibilityMeters);
      if (trafficVolume) formData.append("traffic_volume_level", trafficVolume);
      if (notes.trim()) formData.append("notes", notes.trim());
      if (reportedBy.trim()) formData.append("reported_by", reportedBy.trim());

      const response = await wildlinkApi.uploadDetectionImage(formData);
      setResult(response);
      await loadReferenceAndHistory();
    } catch (err) {
      setResult(null);
      setUploadError(
        err?.message || "Detection upload failed. Verify backend and YOLO model availability."
      );
    } finally {
      setUploading(false);
    }
  };

  const detectedBoxes = useMemo(() => result?.detected_objects || [], [result]);

  return (
    <div className="space-y-6">
      <DisclaimerBanner
        title="Multi-Stage Wildlife Detection Scope & Limitations"
        items={[
          "Stage 1 (MegaDetector v6 / YOLOE Localization) locates animals and separates them from humans, vehicles, and background clutter. Stage 2 (Google SpeciesNet v4.0.2a, 2,498 taxa) classifies each animal crop independently.",
          "Ambiguous, severely blurry, low-light, distant, or unsupported animals return 'Unknown species — insufficient visual evidence' instead of forcing a COCO guess. Illustrations are flagged and never counted as real wildlife detections or alerts.",
        ]}
      />

      {historyError && (
        <ErrorBanner
          title="Reference Data Warning"
          message={historyError}
          onRetry={loadReferenceAndHistory}
        />
      )}

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        {/* Upload & Context Form */}
        <form
          onSubmit={handleSubmit}
          className="space-y-4 rounded-2xl border border-moss-200 bg-white p-5 shadow-sm lg:col-span-5"
        >
          <div>
            <h2 className="text-base font-semibold text-slate-900">
              Upload Roadside Image
            </h2>
            <p className="text-xs text-slate-500">
              Validated server-side for MIME type, header integrity, and 10 MB size cap
            </p>
          </div>

          <div
            onDragOver={(e) => {
              e.preventDefault();
              setIsDragging(true);
            }}
            onDragLeave={() => setIsDragging(false)}
            onDrop={handleDrop}
            onClick={() => fileInputRef.current?.click()}
            role="button"
            tabIndex={0}
            onKeyDown={(e) => {
              if (e.key === "Enter" || e.key === " ") {
                e.preventDefault();
                fileInputRef.current?.click();
              }
            }}
            className={`flex cursor-pointer flex-col items-center justify-center rounded-2xl border-2 border-dashed p-6 text-center transition ${
              isDragging
                ? "border-emerald-500 bg-emerald-50/70"
                : "border-moss-200 bg-moss-50/60 hover:border-emerald-400"
            }`}
          >
            <UploadCloud className="h-8 w-8 text-emerald-700" aria-hidden="true" />
            <p className="mt-2 text-sm font-medium text-slate-800">
              {selectedFile ? selectedFile.name : "Drag & drop an image or click to browse"}
            </p>
            <p className="mt-1 text-xs text-slate-500">
              JPEG, PNG, or WEBP up to 10 MB
            </p>
            <input
              ref={fileInputRef}
              type="file"
              accept=".jpg,.jpeg,.png,.webp,image/jpeg,image/png,image/webp"
              onChange={(e) => handleFileSelected(e.target.files?.[0])}
              className="sr-only"
              aria-label="Select wildlife image file"
            />
          </div>

          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <label className="block text-xs">
              <span className="font-medium text-slate-700">Camera Station (Optional)</span>
              <select
                value={cameraId}
                onChange={(e) => handleCameraChange(e.target.value)}
                className="mt-1 w-full rounded-xl border border-moss-200 bg-white px-3 py-2 text-xs text-slate-800 focus:border-emerald-500 focus:outline-none"
              >
                <option value="">None specified</option>
                {cameras.map((cam) => (
                  <option key={cam.id} value={cam.id}>
                    {cam.camera_code} — {cam.name}
                  </option>
                ))}
              </select>
            </label>

            <label className="block text-xs">
              <span className="font-medium text-slate-700">Road Segment (Optional)</span>
              <select
                value={roadSegmentId}
                onChange={(e) => setRoadSegmentId(e.target.value)}
                className="mt-1 w-full rounded-xl border border-moss-200 bg-white px-3 py-2 text-xs text-slate-800 focus:border-emerald-500 focus:outline-none"
              >
                <option value="">None (skip risk integration)</option>
                {roadSegments.map((seg) => (
                  <option key={seg.id} value={seg.id}>
                    {seg.code} — {seg.name}
                  </option>
                ))}
              </select>
            </label>
          </div>

          <label className="block text-xs">
            <div className="flex items-center justify-between font-medium text-slate-700">
              <span>Confidence Threshold</span>
              <span className="font-mono font-semibold text-emerald-800">
                {Number(confidenceThreshold).toFixed(2)}
              </span>
            </div>
            <input
              type="range"
              min="0.05"
              max="0.95"
              step="0.05"
              value={confidenceThreshold}
              onChange={(e) => setConfidenceThreshold(e.target.value)}
              className="mt-1.5 w-full accent-emerald-600"
            />
          </label>

          <div className="grid grid-cols-2 gap-3 text-xs">
            <label className="block">
              <span className="font-medium text-slate-700">Weather</span>
              <select
                value={weatherCondition}
                onChange={(e) => setWeatherCondition(e.target.value)}
                className="mt-1 w-full rounded-xl border border-moss-200 bg-white px-3 py-2 text-xs"
              >
                <option value="">Omit (default)</option>
                <option value="clear">Clear</option>
                <option value="rain">Rain</option>
                <option value="fog">Fog</option>
                <option value="storm">Storm</option>
              </select>
            </label>

            <label className="block">
              <span className="font-medium text-slate-700">Time of Day</span>
              <select
                value={timeOfDay}
                onChange={(e) => setTimeOfDay(e.target.value)}
                className="mt-1 w-full rounded-xl border border-moss-200 bg-white px-3 py-2 text-xs"
              >
                <option value="">Omit (derive)</option>
                <option value="dawn">Dawn</option>
                <option value="day">Day</option>
                <option value="dusk">Dusk</option>
                <option value="night">Night</option>
              </select>
            </label>

            <label className="block">
              <span className="font-medium text-slate-700">Visibility (m)</span>
              <input
                type="number"
                min="0"
                max="50000"
                placeholder="e.g. 120"
                value={visibilityMeters}
                onChange={(e) => setVisibilityMeters(e.target.value)}
                className="mt-1 w-full rounded-xl border border-moss-200 px-3 py-2 text-xs"
              />
            </label>

            <label className="block">
              <span className="font-medium text-slate-700">Traffic Volume</span>
              <select
                value={trafficVolume}
                onChange={(e) => setTrafficVolume(e.target.value)}
                className="mt-1 w-full rounded-xl border border-moss-200 bg-white px-3 py-2 text-xs"
              >
                <option value="">Omit (default)</option>
                <option value="low">Low</option>
                <option value="moderate">Moderate</option>
                <option value="high">High</option>
              </select>
            </label>
          </div>

          <div className="grid grid-cols-1 gap-3 text-xs sm:grid-cols-2">
            <label className="block">
              <span className="font-medium text-slate-700">Reported By</span>
              <input
                type="text"
                placeholder="Operator / Station"
                value={reportedBy}
                onChange={(e) => setReportedBy(e.target.value)}
                className="mt-1 w-full rounded-xl border border-moss-200 px-3 py-2 text-xs"
              />
            </label>
            <label className="block">
              <span className="font-medium text-slate-700">Notes</span>
              <input
                type="text"
                placeholder="Optional field context"
                value={notes}
                onChange={(e) => setNotes(e.target.value)}
                className="mt-1 w-full rounded-xl border border-moss-200 px-3 py-2 text-xs"
              />
            </label>
          </div>

          <button
            type="submit"
            disabled={uploading}
            className="inline-flex w-full items-center justify-center gap-2 rounded-xl bg-emerald-600 px-4 py-2.5 text-sm font-semibold text-white shadow-sm transition hover:bg-emerald-700 disabled:cursor-not-allowed disabled:opacity-60"
          >
            {uploading ? (
              <>
                <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
                Running YOLO Inference...
              </>
            ) : (
              <>
                <Camera className="h-4 w-4" aria-hidden="true" />
                Analyze Image
              </>
            )}
          </button>
        </form>

        {/* Preview + Results */}
        <div className="space-y-5 lg:col-span-7">
          {uploadError && (
            <ErrorBanner
              title="Detection Error"
              message={uploadError}
            />
          )}

          {!previewUrl && !result && (
            <EmptyState
              icon={FileImage}
              title="No image uploaded yet"
              description="Select or drop a roadside wildlife photo on the left to preview it and run YOLO animal detection."
            />
          )}

          {previewUrl && (
            <div className="rounded-2xl border border-moss-200 bg-white p-4 shadow-sm">
              <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
                <h3 className="text-sm font-semibold text-slate-900">
                  Image Preview &amp; Bounding Box Overlay
                </h3>
                <div className="flex flex-wrap items-center gap-3">
                  {result && (
                    <label className="inline-flex cursor-pointer items-center gap-1.5 text-xs font-medium text-slate-700">
                      <input
                        type="checkbox"
                        checked={showFaceBoxes}
                        onChange={(e) => setShowFaceBoxes(e.target.checked)}
                        className="rounded border-moss-200 text-sky-600 focus:ring-sky-500"
                      />
                      Show Face Regions
                    </label>
                  )}
                  {result && (
                    <span className="font-mono text-xs text-slate-500">
                      {result.image_width}×{result.image_height}px · {result.model_name}
                    </span>
                  )}
                </div>
              </div>
              <div className="flex justify-center overflow-hidden rounded-xl border border-moss-200 bg-slate-950">
                <div className="relative inline-block max-w-full">
                  <img
                    src={previewUrl}
                    alt="Uploaded wildlife preview"
                    className="block max-h-[420px] w-auto max-w-full"
                  />
                  {result && result.image_width > 0 && detectedBoxes.length > 0 && (
                    <svg
                      viewBox={`0 0 ${result.image_width} ${result.image_height}`}
                      preserveAspectRatio="none"
                      className="pointer-events-none absolute inset-0 h-full w-full"
                      aria-label="YOLO bounding boxes"
                    >
                      {detectedBoxes.map((box, idx) => {
                        const [x1, y1, x2, y2] = box.bbox;
                        const w = Math.max(1, x2 - x1);
                        const h = Math.max(1, y2 - y1);
                        const strokeW = Math.max(2, result.image_width * 0.004);
                        const fontSize = Math.max(12, result.image_width * 0.024);
                        const isUnknownOrUncertain =
                          box.mapped_species === "unknown" ||
                          box.identification_status !== "identified";
                        const boxStroke = box.is_illustration
                          ? "#8B5CF6"
                          : isUnknownOrUncertain
                          ? "#F59E0B"
                          : "#10B981";
                        const boxFill = box.is_illustration
                          ? "rgba(139, 92, 246, 0.14)"
                          : isUnknownOrUncertain
                          ? "rgba(245, 158, 11, 0.14)"
                          : "rgba(16, 185, 129, 0.14)";
                        const labelText =
                          box.mapped_species === "unknown"
                            ? `Unknown (${formatPercent(box.confidence)})`
                            : `${formatSpeciesName(box.mapped_species)} ${formatPercent(box.confidence)}`;
                        return (
                          <g key={idx}>
                            <rect
                              x={x1}
                              y={y1}
                              width={w}
                              height={h}
                              fill={boxFill}
                              stroke={boxStroke}
                              strokeWidth={strokeW}
                            />
                            {showFaceBoxes && Array.isArray(box.face_bbox) && box.face_bbox.length === 4 && (
                              <rect
                                data-testid="animal-face-bbox"
                                x={box.face_bbox[0]}
                                y={box.face_bbox[1]}
                                width={Math.max(1, box.face_bbox[2] - box.face_bbox[0])}
                                height={Math.max(1, box.face_bbox[3] - box.face_bbox[1])}
                                fill="rgba(56, 189, 248, 0.10)"
                                stroke="#38BDF8"
                                strokeDasharray="6 4"
                                strokeWidth={Math.max(1.5, strokeW * 0.8)}
                              />
                            )}
                            <text
                              x={x1}
                              y={Math.max(fontSize, y1 - 6)}
                              fill="#ECFDF5"
                              fontSize={fontSize}
                              fontWeight="700"
                            >
                              #{idx + 1} {labelText}
                            </text>
                          </g>
                        );
                      })}
                    </svg>
                  )}
                </div>
              </div>
            </div>
          )}

          {result && (
            <div className="space-y-4 rounded-2xl border border-moss-200 bg-white p-5 shadow-sm">
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-moss-100 pb-3">
                <div>
                  <h3 className="text-base font-semibold text-slate-900">
                    Detection Summary
                  </h3>
                  <p className="text-xs text-slate-600">{result.message}</p>
                  {result.pipeline_stage_summary && (
                    <p className="mt-0.5 font-mono text-[11px] text-slate-500">
                      Pipeline: {result.pipeline_stage_summary} · {result.model_version}
                    </p>
                  )}
                </div>
                <span className="rounded-full bg-emerald-50 px-3 py-1 font-mono text-xs font-bold text-emerald-800">
                  {result.total_animals_detected} animal(s)
                </span>
              </div>

              {result.is_illustration_detected && (
                <div
                  role="alert"
                  className="rounded-xl border border-violet-200 bg-violet-50 p-3.5 text-xs text-violet-950"
                >
                  <p className="font-semibold">
                    Illustration / Artwork Detected (
                    {formatPercent(result.illustration_confidence ?? 0)})
                  </p>
                  <p className="mt-1">
                    This upload appears to be a drawing, illustration, or rendered artwork rather
                    than a real camera-trap or roadside photograph. It has been excluded from real
                    wildlife detections, corridor risk updates, and road-safety alerts.
                  </p>
                </div>
              )}

              {result.image_quality?.quality_warnings?.length > 0 && (
                <div className="rounded-xl border border-amber-200 bg-amber-50 p-3 text-xs text-amber-950">
                  <p className="font-semibold">Image Quality &amp; Uncertainty Signals</p>
                  <ul className="mt-1 list-disc space-y-0.5 pl-4">
                    {result.image_quality.quality_warnings.map((warn, i) => (
                      <li key={i}>{warn}</li>
                    ))}
                  </ul>
                </div>
              )}

              {result.generated_alert && (
                <div className="rounded-xl border border-rose-200 bg-rose-50 p-3.5 text-xs text-rose-900">
                  <div className="flex items-start gap-2.5">
                    <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0 text-rose-600" />
                    <div>
                      <p className="font-semibold">{result.generated_alert.title}</p>
                      <p className="mt-1">{result.generated_alert.message}</p>
                      <p className="mt-1 font-semibold uppercase tracking-wide text-rose-700">
                        Automated situational alert — NOT a verified collision incident
                      </p>
                    </div>
                  </div>
                </div>
              )}

              {detectedBoxes.length === 0 ? (
                <div className="rounded-xl border border-moss-200 bg-moss-50 p-4 text-xs text-slate-700">
                  <p className="font-semibold">
                    No animals detected above threshold {result.confidence_threshold.toFixed(2)}.
                  </p>
                  {result.ignored_non_animal_classes?.length > 0 && (
                    <p className="mt-1">
                      Ignored non-animal objects: {result.ignored_non_animal_classes.join(", ")}
                    </p>
                  )}
                  {result.unsupported_classes_seen?.length > 0 && (
                    <p className="mt-1 text-amber-800">
                      Unsupported classes seen: {result.unsupported_classes_seen.join(", ")}
                    </p>
                  )}
                </div>
              ) : (
                <div className="space-y-3">
                  {detectedBoxes.map((obj, idx) => {
                    const isUnknown = obj.mapped_species === "unknown";
                    const isUncertain =
                      isUnknown || obj.identification_status !== "identified";
                    const statusBadgeClass = isUnknown
                      ? "border-amber-300 bg-amber-100 text-amber-900"
                      : isUncertain
                      ? "border-amber-200 bg-amber-50 text-amber-800"
                      : "border-emerald-200 bg-emerald-50 text-emerald-800";
                    const statusLabel = isUnknown
                      ? "Unknown — Insufficient Evidence"
                      : obj.identification_status === "uncertain_needs_review"
                      ? "Uncertain — Review Recommended"
                      : "Identified Wildlife Match";
                    return (
                      <div
                        key={idx}
                        data-testid={`detected-animal-card-${idx}`}
                        className="rounded-xl border border-moss-200 bg-moss-50/40 p-3.5 text-xs"
                      >
                        <div className="flex flex-wrap items-start justify-between gap-2">
                          <div>
                            <div className="flex flex-wrap items-center gap-2">
                              <span className="font-mono text-[11px] font-bold text-slate-500">
                                Animal #{idx + 1}
                              </span>
                              <span className="text-sm font-bold text-slate-900">
                                {obj.display_species_name || formatSpeciesName(obj.mapped_species)}
                              </span>
                            </div>
                            <p className="mt-0.5 text-[11px] text-slate-600">
                              Stage 1 match: <span className="font-mono">{obj.raw_class_name}</span>
                              {obj.localization_confidence != null &&
                                ` (${formatPercent(obj.localization_confidence)})`}{" "}
                              · Species score:{" "}
                              <span className="font-mono font-semibold text-emerald-800">
                                {formatPercent(obj.species_confidence ?? obj.confidence)}
                              </span>
                            </p>
                          </div>

                          <span
                            className={`rounded-full border px-2.5 py-0.5 text-[11px] font-semibold ${statusBadgeClass}`}
                          >
                            {statusLabel}
                          </span>
                        </div>

                        <div className="mt-2 flex flex-wrap gap-3 font-mono text-[11px] text-slate-600">
                          <span>
                            Body Box: [{obj.bbox.map((v) => Math.round(v)).join(", ")}]
                          </span>
                          {Array.isArray(obj.face_bbox) && obj.face_bbox.length === 4 && (
                            <span className="text-sky-700">
                              Face Region: [{obj.face_bbox.map((v) => Math.round(v)).join(", ")}]
                            </span>
                          )}
                        </div>

                        {obj.uncertainty_reason && (
                          <p className="mt-2 rounded-lg border border-amber-200 bg-amber-50/90 px-2.5 py-1.5 text-[11px] text-amber-950">
                            Uncertainty Warning: {obj.uncertainty_reason}
                          </p>
                        )}

                        {obj.top_candidates?.length > 0 && (
                          <div className="mt-2 flex flex-wrap items-center gap-1.5 text-[11px]">
                            <span className="font-semibold text-slate-600">Top Candidates:</span>
                            {obj.top_candidates.slice(0, 3).map((cand) => (
                              <span
                                key={cand.species_code}
                                className="rounded-md border border-moss-200 bg-white px-2 py-0.5 font-mono text-slate-700"
                              >
                                {cand.display_name} {formatPercent(cand.confidence)}
                              </span>
                            ))}
                          </div>
                        )}
                      </div>
                    );
                  })}
                </div>
              )}

              {/* Risk integration box */}
              <div className="rounded-xl border border-moss-200 bg-moss-50/70 p-4 text-xs">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="font-semibold text-slate-900">
                    Integrated Collision Risk Assessment
                  </span>
                  {result.risk_assessment ? (
                    <RiskBadge level={result.risk_assessment.risk_category} />
                  ) : (
                    <span className="text-slate-500">Skipped</span>
                  )}
                </div>
                <p className="mt-1 text-slate-600">{result.risk_integration_note}</p>
                {result.risk_assessment && (
                  <div className="mt-2 space-y-1">
                    <p className="font-mono text-slate-800">
                      Score: <strong>{formatPercent(result.risk_assessment.risk_score)}</strong> ·{" "}
                      Model: {result.risk_assessment.model_version}{" "}
                      {result.risk_assessment.is_synthetic_model ? "(Synthetic Model)" : ""}
                    </p>
                    <p className="text-slate-600">
                      Factors: {result.risk_assessment.contributing_factors.join(" · ")}
                    </p>
                  </div>
                )}
              </div>

              <div className="text-[11px] text-slate-500">
                <p>
                  <strong>Safe Storage Filename:</strong>{" "}
                  <span className="font-mono">{result.image_filename}</span> ·{" "}
                  <strong>Supported Classes:</strong> {result.supported_classes.join(", ")}
                </p>
              </div>
            </div>
          )}
        </div>
      </div>

      {/* Detection History */}
      <section className="rounded-2xl border border-moss-200 bg-white p-5 shadow-sm">
        <div className="flex items-center justify-between">
          <div>
            <h2 className="text-base font-semibold text-slate-900">
              Recent Detection History
            </h2>
            <p className="text-xs text-slate-500">
              Stored in SQLite `detections` (internal server file paths are never exposed)
            </p>
          </div>
          <span className="inline-flex items-center gap-1 text-xs font-medium text-emerald-700">
            <CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" />
            {history.length} recent shown
          </span>
        </div>

        {history.length === 0 ? (
          <div className="mt-4">
            <EmptyState
              icon={AlertTriangle}
              title="No detections recorded yet"
              description="Upload an image above to record detections."
            />
          </div>
        ) : (
          <div className="mt-4 overflow-x-auto">
            <table className="min-w-full divide-y divide-moss-100 text-left text-xs">
              <thead>
                <tr className="text-slate-500">
                  <th className="py-2 pr-3 font-semibold">ID</th>
                  <th className="py-2 pr-3 font-semibold">Species</th>
                  <th className="py-2 pr-3 font-semibold">Count</th>
                  <th className="py-2 pr-3 font-semibold">Confidence</th>
                  <th className="py-2 pr-3 font-semibold">Source</th>
                  <th className="py-2 pr-3 font-semibold">Safe Filename</th>
                  <th className="py-2 pr-3 font-semibold">Provenance</th>
                  <th className="py-2 font-semibold">Observed</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-moss-100">
                {history.map((item) => (
                  <tr key={item.id} className="hover:bg-moss-50/70">
                    <td className="py-2.5 pr-3 font-mono text-slate-700">#{item.id}</td>
                    <td className="py-2.5 pr-3 font-semibold text-slate-900">
                      {formatSpeciesName(item.species)}
                    </td>
                    <td className="py-2.5 pr-3 font-mono">{item.animal_count}</td>
                    <td className="py-2.5 pr-3 font-mono">
                      {item.confidence != null ? formatPercent(item.confidence) : "—"}
                    </td>
                    <td className="py-2.5 pr-3">{item.source_type}</td>
                    <td className="py-2.5 pr-3 font-mono text-[11px] text-slate-600">
                      {item.image_filename || "—"}
                    </td>
                    <td className="py-2.5 pr-3">
                      <DataProvenanceBadge
                        isSynthetic={item.is_synthetic}
                        label={item.is_synthetic ? "SYNTHETIC" : "UPLOAD"}
                      />
                    </td>
                    <td className="py-2.5 text-slate-600">
                      {formatDateTime(item.observed_at)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {/* Global Extensible Species Catalogue & YOLO Capability Disclosure */}
      {speciesCatalogue && (
        <section className="rounded-2xl border border-moss-200 bg-white p-5 shadow-sm">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <h2 className="text-base font-semibold text-slate-900">
                Global Regional Species Catalogue &amp; Detector Support
              </h2>
              <p className="text-xs text-slate-500">
                Active detector: {speciesCatalogue.active_yolo_model} ·{" "}
                {speciesCatalogue.yolo_coco_supported_count}/{speciesCatalogue.total} shown classes
                supported by COCO weights
              </p>
            </div>
            <div className="flex flex-wrap items-center gap-2 text-xs">
              <select
                aria-label="Filter species catalogue by continent"
                value={speciesContinent}
                onChange={(e) => setSpeciesContinent(e.target.value)}
                className="rounded-xl border border-moss-200 bg-moss-50 px-3 py-1.5"
              >
                <option value="">All Continents</option>
                <option value="AS">Asia (AS)</option>
                <option value="AF">Africa (AF)</option>
                <option value="EU">Europe (EU)</option>
                <option value="NA">North America (NA)</option>
                <option value="SA">South America (SA)</option>
                <option value="OC">Australia &amp; Oceania (OC)</option>
              </select>
              <input
                type="text"
                aria-label="Search global species catalogue"
                placeholder="Search species or region..."
                value={speciesSearch}
                onChange={(e) => setSpeciesSearch(e.target.value)}
                className="rounded-xl border border-moss-200 bg-moss-50 px-3 py-1.5"
              />
            </div>
          </div>

          <div className="mt-4 grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">
            {(speciesCatalogue.items || []).slice(0, 12).map((sp) => (
              <div
                key={sp.species_code}
                className="rounded-xl border border-moss-200 bg-moss-50/50 p-3 text-xs"
              >
                <div className="flex items-start justify-between gap-2">
                  <div>
                    <div className="font-semibold text-slate-900">{sp.common_name}</div>
                    <div className="italic text-[11px] text-slate-500">{sp.scientific_name}</div>
                  </div>
                  <span
                    className={`shrink-0 rounded-full px-2 py-0.5 text-[10px] font-semibold ${
                      sp.yolo_coco_supported
                        ? "bg-emerald-100 text-emerald-800"
                        : "bg-amber-100 text-amber-800"
                    }`}
                  >
                    {sp.yolo_coco_supported ? "COCO YOLO" : "Custom Needed"}
                  </span>
                </div>
                <p className="mt-1.5 text-[11px] text-slate-600">
                  Continents: {sp.continents.join(", ")} · Hazard weight: {sp.hazard_weight}
                </p>
                <p className="mt-1 text-[11px] text-slate-500">{sp.detection_notes}</p>
              </div>
            ))}
          </div>
        </section>
      )}
    </div>
  );
}
