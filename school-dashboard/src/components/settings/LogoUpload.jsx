// school-dashboard/src/components/settings/LogoUpload.jsx
// Session 6 — drop into the school Settings page

import { useState } from "react";
import api from "../../lib/api"; // your existing axios/fetch wrapper

const MAX_SIZE_MB = 2;
const ALLOWED_TYPES = ["image/png", "image/jpeg", "image/webp"];

export default function LogoUpload({ currentLogoUrl, onUpdated }) {
  const [preview, setPreview] = useState(currentLogoUrl || null);
  const [uploading, setUploading] = useState(false);
  const [error, setError] = useState("");

  const handleFileChange = async (e) => {
    const file = e.target.files?.[0];
    if (!file) return;

    setError("");

    if (!ALLOWED_TYPES.includes(file.type)) {
      setError("Please upload a PNG, JPEG, or WebP image.");
      return;
    }
    if (file.size > MAX_SIZE_MB * 1024 * 1024) {
      setError(`Logo must be under ${MAX_SIZE_MB}MB.`);
      return;
    }

    // Local preview before upload completes
    setPreview(URL.createObjectURL(file));
    setUploading(true);

    try {
      const formData = new FormData();
      formData.append("file", file);

      const res = await api.post("/school/logo", formData, {
        headers: { "Content-Type": "multipart/form-data" },
      });

      onUpdated?.(res.data.logo_url);
    } catch (err) {
      setError("Upload failed. Please try again.");
      setPreview(currentLogoUrl || null);
    } finally {
      setUploading(false);
    }
  };

  const handleRemove = async () => {
    setUploading(true);
    try {
      await api.delete("/school/logo");
      setPreview(null);
      onUpdated?.(null);
    } catch {
      setError("Could not remove logo. Please try again.");
    } finally {
      setUploading(false);
    }
  };

  return (
    <div className="space-y-3">
      <label className="block text-sm font-medium text-gray-700">
        School Logo
      </label>

      <div className="flex items-center gap-4">
        <div className="w-20 h-20 rounded-lg border border-gray-200 flex items-center justify-center overflow-hidden bg-gray-50">
          {preview ? (
            <img
              src={preview}
              alt="School logo"
              className="w-full h-full object-contain"
            />
          ) : (
            <span className="text-xs text-gray-400 text-center px-2">
              No logo
            </span>
          )}
        </div>

        <div className="flex flex-col gap-2">
          <label className="cursor-pointer text-sm font-medium text-blue-600 hover:text-blue-700">
            {uploading ? "Uploading..." : "Upload logo"}
            <input
              type="file"
              accept="image/png,image/jpeg,image/webp"
              className="hidden"
              onChange={handleFileChange}
              disabled={uploading}
            />
          </label>

          {preview && (
            <button
              type="button"
              onClick={handleRemove}
              disabled={uploading}
              className="text-sm text-red-600 hover:text-red-700 text-left"
            >
              Remove logo
            </button>
          )}
        </div>
      </div>

      <p className="text-xs text-gray-500">
        PNG with transparent background recommended. Max {MAX_SIZE_MB}MB.
        Appears on receipts and the parent payment page.
      </p>

      {error && <p className="text-xs text-red-600">{error}</p>}
    </div>
  );
}
