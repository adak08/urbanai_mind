"use client";

import { useActionState, useCallback, useEffect, useRef, useState } from "react";
import { AnimatePresence, m } from "motion/react";
import { CheckCircle2, MapPin, Send } from "lucide-react";
import { signIn, signInOfficial, submitReport } from "./actions";
import { CATEGORIES } from "./categories";
import PinMap from "./pin-map";
import { MAX_REPORT_PHOTO_BYTES } from "./photo-policy";

const inputClass = "mt-1 w-full rounded-md border border-stone-400 bg-white px-3 py-2 text-stone-950";
const buttonClass = "ui-button ui-button-primary disabled:opacity-60";

export function ReportSignIn({ expired, official = false }) {
  const [state, action, pending] = useActionState(official ? signInOfficial : signIn, null);
  const role = official ? "official" : "citizen";
  const title = official ? "Official" : "Citizen";
  return (
    <section aria-labelledby="report-sign-in" className="max-w-lg rounded-xl border border-stone-300 bg-white p-5 sm:p-6">
      <h2 id="report-sign-in" className="text-xl font-semibold">{title} sign-in</h2>
      <p className="mt-2 text-sm text-stone-700">
        {expired && <>Your {role} access has expired or was denied. </>}
        Use the {role} access token from your local reporting credential file.
      </p>
      <form action={action} className="mt-4 space-y-4">
        <label className="block text-sm font-medium">
          {title} access token
          <input type="password" name="token" autoComplete="off" required maxLength={1024} className={inputClass} />
        </label>
        {state?.error && <p role="alert" className="text-sm text-red-800">{state.error}</p>}
        <button type="submit" className={buttonClass} disabled={pending}>{pending ? "Signing in…" : "Sign in"}</button>
      </form>
    </section>
  );
}

function PinFields() {
  const [showMap, setShowMap] = useState(false);
  const [latitude, setLatitude] = useState("");
  const [longitude, setLongitude] = useState("");
  const [confirmed, setConfirmed] = useState(false);
  const [accuracy, setAccuracy] = useState(null);
  const [locating, setLocating] = useState(false);
  const [notice, setNotice] = useState("");
  const locationRequest = useRef(0);
  useEffect(() => () => { locationRequest.current += 1; }, []);

  const choosePin = useCallback((lat, lon) => {
    locationRequest.current += 1;
    setLatitude(lat);
    setLongitude(lon);
    setConfirmed(false);
    setAccuracy(null);
    setLocating(false);
    setNotice("");
  }, []);

  function locateDevice() {
    if (!navigator.geolocation) {
      setNotice("Device location is unavailable. Choose a point or enter coordinates instead.");
      return;
    }
    const request = ++locationRequest.current;
    setLocating(true);
    setNotice("");
    navigator.geolocation.getCurrentPosition(({ coords }) => {
      if (request !== locationRequest.current) return;
      setLocating(false);
      if (![coords.latitude, coords.longitude, coords.accuracy].every(Number.isFinite) || coords.accuracy < 0) {
        setNotice("Device location is unavailable. Choose a point or enter coordinates instead.");
        return;
      }
      setLatitude(String(coords.latitude));
      setLongitude(String(coords.longitude));
      setAccuracy(coords.accuracy);
      setConfirmed(false);
      setShowMap(true);
    }, ({ code }) => {
      if (request !== locationRequest.current) return;
      setLocating(false);
      setNotice(code === 1
        ? "Location permission was denied. You can still use a manual pin or submit without a location."
        : "Could not get your device location. Try again or use a manual pin.");
    }, { enableHighAccuracy: true, timeout: 10000, maximumAge: 0 });
  }
  return (
    <fieldset className="min-w-0 rounded-md border border-stone-300 p-3">
      <legend className="px-1 text-sm font-semibold"><span className="inline-flex items-center gap-1"><MapPin size={14} /> Incident location (optional)</span></legend>
      <p className="text-sm text-stone-700">Use your device location only when it marks the incident. You can also choose a point inside the approximate Chandigarh pilot outline.</p>
      <div className="my-2 flex flex-wrap gap-x-4 gap-y-2">
        <button type="button" className="text-sm font-medium text-emerald-900 underline disabled:opacity-60" disabled={locating} onClick={locateDevice}>
          {locating ? "Getting device location…" : "Use device location"}
        </button>
        <button
          type="button" aria-expanded={showMap} aria-controls="report-map-panel"
          className="text-sm font-medium text-emerald-900 underline" onClick={() => setShowMap(!showMap)}
        >
          {showMap ? "Hide map" : "Choose a point on the map"}
        </button>
      </div>
      {notice && <p role="status" className="mb-2 text-sm text-stone-700">{notice}</p>}
      {accuracy !== null && <>
        <input type="hidden" name="locationSource" value="gps" />
        <input type="hidden" name="locationAccuracy" value={accuracy} />
        <p role="status" className="mb-2 text-sm text-stone-700">
          Device location accuracy: about {Math.round(accuracy)} m. Move the pin if the incident is elsewhere.
        </p>
      </>}
      <div id="report-map-panel">
        <AnimatePresence initial={false}>{showMap && <m.div initial={{ opacity: 0, y: 5 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0 }}>
          <PinMap latitude={latitude} longitude={longitude} choosePin={choosePin} />
        </m.div>}</AnimatePresence>
      </div>
      <div className="mt-2 grid gap-3 sm:grid-cols-2">
        <label className="text-sm font-medium">
          Latitude
          <input
            name="latitude" type="number" inputMode="decimal" min="-90" max="90" step="any" value={latitude}
            onChange={(event) => choosePin(event.target.value, longitude)} className={inputClass}
          />
        </label>
        <label className="text-sm font-medium">
          Longitude
          <input
            name="longitude" type="number" inputMode="decimal" min="-180" max="180" step="any" value={longitude}
            onChange={(event) => choosePin(latitude, event.target.value)} className={inputClass}
          />
        </label>
      </div>
      {(latitude || longitude) && (
        <div className="mt-3 flex flex-wrap items-center gap-x-4 gap-y-2 text-sm">
          <label className="flex items-center gap-2">
            <input type="checkbox" name="confirmed" checked={confirmed} onChange={(event) => setConfirmed(event.target.checked)} />
            I confirm this is the incident location.
          </label>
          <button type="button" className="text-emerald-900 underline" onClick={() => choosePin("", "")}>Remove pin</button>
        </div>
      )}
    </fieldset>
  );
}

function ReportFields({ draftId, pending, action, state }) {
  const [description, setDescription] = useState("");
  const [category, setCategory] = useState("");
  const [observedAt, setObservedAt] = useState("");
  const [photo, setPhoto] = useState(null);
  const [photoError, setPhotoError] = useState("");
  const photoInput = useRef(null);

  function choosePhoto(event) {
    const file = event.target.files?.[0];
    if (file && file.size > MAX_REPORT_PHOTO_BYTES) {
      setPhoto(null);
      setPhotoError("Choose a photo no larger than 4 MiB.");
      event.target.value = "";
    } else {
      setPhoto(file ?? null);
      setPhotoError("");
    }
  }

  function submit(data) {
    if (photo) data.set("photo", photo);
    action(data);
  }

  return (
    <form action={submit} className="mt-4 space-y-3">
      {state?.error && <p role="alert" className="rounded-md bg-red-50 p-3 text-sm text-red-900">{state.error}</p>}
      {state?.reportId && (
        <m.p role="status" initial={{ opacity: 0, y: -5 }} animate={{ opacity: 1, y: 0 }} className="rounded-md bg-emerald-50 p-3 text-sm text-emerald-950">
          <CheckCircle2 size={16} className="mr-1 inline" /> Report submitted. <a className="underline" href={`/reports#report-${state.reportId}`}>View it in My reports</a>.
        </m.p>
      )}
    <fieldset disabled={pending} className="min-w-0 space-y-4 disabled:opacity-70">
      <input type="hidden" name="requestKey" value={draftId} />
      <label className="block text-sm font-medium">
        Description
        <textarea
          name="description" required rows={5} maxLength={2000} className={inputClass}
          value={description} onChange={(event) => setDescription(event.target.value)}
        />
      </label>
      <div className="grid gap-3 sm:grid-cols-2">
        <label className="text-sm font-medium">
          Category (optional)
          <select
            name="category" className={inputClass} value={category}
            onChange={(event) => setCategory(event.target.value)}
          >
            <option value="">Choose a category</option>
            {Object.entries(CATEGORIES).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
          </select>
        </label>
        <label className="text-sm font-medium">
          Observed at (IST, optional)
          <input
            name="observedAt" type="datetime-local" className={inputClass} value={observedAt}
            onChange={(event) => setObservedAt(event.target.value)}
          />
        </label>
      </div>
      <PinFields />
      <div>
        <label className="block text-sm font-medium">
          Photo (optional)
          <input ref={photoInput} type="file" accept="image/jpeg,image/png" onChange={choosePhoto} className={inputClass} />
        </label>
        <p className="mt-1 text-xs text-stone-700">JPEG or PNG, up to 4 MiB. Visible to you and officials reviewing your report.</p>
        {photoError && <p className="mt-1 text-sm text-red-800" role="alert">{photoError}</p>}
        {photo && (
          <p className="mt-1 break-words text-sm">
            Selected: {photo.name}{" "}
            <button type="button" className="text-emerald-900 underline" onClick={() => { photoInput.current.value = ""; setPhoto(null); }}>Remove photo</button>
          </p>
        )}
      </div>
      <button type="submit" className={buttonClass} disabled={pending}><Send size={15} />{pending ? "Submitting…" : "Submit report"}</button>
    </fieldset>
    </form>
  );
}

export default function ReportForm({ initialDraft }) {
  const [firstDraft] = useState(initialDraft);
  const [state, action, pending] = useActionState(submitReport, null);
  const draft = state?.nextDraft ?? firstDraft;
  return (
    <section aria-labelledby="report-form-title" className="min-w-0 rounded-xl border border-stone-300 bg-white p-5 sm:p-6">
      <h2 id="report-form-title" className="text-xl font-semibold">Submit a report</h2>
      <p className="mt-2 text-sm text-stone-700">Your report is private and enters the project’s internal review queue.</p>
      <ReportFields key={draft} draftId={draft} pending={pending} action={action} state={state} />
    </section>
  );
}
