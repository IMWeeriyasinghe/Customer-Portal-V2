"use client";

import { useState } from "react";
import { useAuthContext } from "@/lib/AuthContext";
import type { CatalogueProduct, ProductImage, ProductVariant } from "@/lib/api";
import { config } from "@/lib/config";
import { useAuthenticatedImage } from "@/lib/useAuthenticatedImage";

/**
 * Branded Merchandise product presentation (v2.20.0), shared by the customer
 * request form and the Management preview so both show exactly the same
 * thing. Images are served by an authorization-checked endpoint, so they are
 * fetched with the caller's auth headers; until (or unless) they load, a
 * neutral placeholder is shown - never a broken image.
 */
export function ProductImageView({
  image,
  alt,
  className = "",
}: {
  image: ProductImage | null | undefined;
  alt: string;
  className?: string;
}) {
  const { headers } = useAuthContext();
  const src = useAuthenticatedImage(image ? `${config.apiBaseUrl}${image.url}` : null, headers);
  if (!image || !src) {
    return (
      <div
        role="img"
        aria-label={image ? `${alt} (loading)` : `${alt}: no photograph yet`}
        className={`flex items-center justify-center bg-slate-100 text-slate-400 ${className}`}
      >
        <svg viewBox="0 0 24 24" className="h-8 w-8" fill="none" stroke="currentColor" strokeWidth="1.5" aria-hidden="true">
          <rect x="3" y="5" width="18" height="14" rx="2" />
          <circle cx="9" cy="10" r="1.5" />
          <path d="m21 16-5-5-8 8" />
        </svg>
      </div>
    );
  }
  // eslint-disable-next-line @next/next/no-img-element -- authenticated blob URL, not a static asset
  return <img src={src} alt={image.alt_text || alt} className={`object-cover ${className}`} />;
}

export function variantLabel(v: Pick<ProductVariant, "size" | "colour">): string {
  return [v.size, v.colour].filter(Boolean).join(" / ") || "Standard";
}

/** True when the product can currently be requested (product + at least one variant available). */
export function isRequestable(p: CatalogueProduct): boolean {
  return p.is_available && p.variants.some((v) => v.is_available);
}

export function ProductCard({
  product,
  selected,
  onSelect,
}: {
  product: CatalogueProduct;
  selected: boolean;
  onSelect: () => void;
}) {
  const requestable = isRequestable(product);
  return (
    <button
      type="button"
      onClick={onSelect}
      aria-pressed={selected}
      className={`flex h-full flex-col overflow-hidden rounded-xl border bg-white text-left transition focus-visible:outline-2 ${
        selected ? "border-orange-400 ring-2 ring-orange-200" : "border-slate-200 hover:border-orange-200"
      }`}
    >
      <ProductImageView image={product.images[0]} alt={product.name} className="aspect-[4/3] w-full" />
      <span className="flex flex-1 flex-col p-3">
        <span className="text-xs uppercase tracking-wide text-slate-500">{product.product_type}</span>
        <span className="font-medium" style={{ color: "var(--dt-text-primary)" }}>
          {product.name}
        </span>
        {product.description && (
          <span className="mt-1 line-clamp-2 text-sm" style={{ color: "var(--dt-text-muted)" }}>
            {product.description}
          </span>
        )}
        <span
          className={`mt-2 inline-flex w-fit rounded-full px-2 py-0.5 text-xs font-medium ${
            requestable ? "bg-green-100 text-green-900" : "bg-slate-200 text-slate-700"
          }`}
        >
          {requestable ? "Available" : "Currently unavailable"}
        </span>
      </span>
    </button>
  );
}

/** Size chart: only values Management entered, always in centimetres. */
export function MeasurementTable({ product }: { product: CatalogueProduct }) {
  const fields = product.measurement_fields;
  const rows = (product.sizes.length ? product.sizes : [""]).filter((r) => product.measurements[r]);
  if (!fields.length || !rows.length) return null;
  return (
    <div className="overflow-x-auto">
      <table className="min-w-full text-sm">
        <caption className="mb-1 text-left text-sm font-medium" style={{ color: "var(--dt-text-primary)" }}>
          Measurements (cm)
        </caption>
        <thead>
          <tr className="border-b border-slate-200 text-left">
            {product.sizes.length > 0 && <th scope="col" className="py-1 pr-3 font-medium">Size</th>}
            {fields.map((f) => (
              <th key={f} scope="col" className="py-1 pr-3 font-medium">
                {f}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r || "standard"} className="border-b border-slate-100">
              {product.sizes.length > 0 && (
                <th scope="row" className="py-1 pr-3 text-left font-medium">
                  {r}
                </th>
              )}
              {fields.map((f) => {
                const v = product.measurements[r]?.[f];
                return (
                  <td key={f} className="py-1 pr-3">
                    {v != null ? (
                      `${v} cm`
                    ) : (
                      <span aria-label="Not provided" className="text-slate-400">
                        —
                      </span>
                    )}
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function findVariant(p: CatalogueProduct, size: string, colour: string): ProductVariant | undefined {
  return p.variants.find((v) => v.size === size && v.colour === colour);
}

/**
 * Product detail with option selection. `onVariant` receives the resolved
 * variant (or null while the selection is incomplete / not offered). Only
 * offered, available combinations can be chosen; unavailable ones are shown
 * as such, never silently swapped for something else.
 */
export function ProductDetail({
  product,
  size,
  colour,
  onChange,
}: {
  product: CatalogueProduct;
  size: string;
  colour: string;
  onChange: (next: { size: string; colour: string }) => void;
}) {
  const [imageIndex, setImageIndex] = useState(0);
  const [showGuide, setShowGuide] = useState(false);
  const images = product.images;
  const current = images[Math.min(imageIndex, Math.max(images.length - 1, 0))];
  const hasSizes = product.sizes.length > 0;
  const hasColours = product.colours.length > 0;
  const sizeAvailable = (s: string) =>
    product.variants.some((v) => v.size === s && v.is_available && (!hasColours || !colour || v.colour === colour));
  const colourAvailable = (c: string) =>
    product.variants.some((v) => v.colour === c && v.is_available && (!hasSizes || !size || v.size === size));
  const chosen = findVariant(product, hasSizes ? size : "", hasColours ? colour : "");
  const complete = (!hasSizes || size) && (!hasColours || colour);

  return (
    <div className="grid gap-5 md:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
      <div>
        <ProductImageView image={current} alt={product.name} className="aspect-square w-full rounded-xl" />
        {images.length > 1 && (
          <div className="mt-2 flex flex-wrap gap-2" role="group" aria-label="Product photographs">
            {images.map((img, i) => (
              <button
                key={img.id}
                type="button"
                onClick={() => setImageIndex(i)}
                aria-label={`Show photograph ${i + 1} of ${images.length}`}
                aria-pressed={i === imageIndex}
                className={`h-14 w-14 overflow-hidden rounded-md border ${i === imageIndex ? "border-orange-400 ring-2 ring-orange-200" : "border-slate-200"}`}
              >
                <ProductImageView image={img} alt="" className="h-full w-full" />
              </button>
            ))}
          </div>
        )}
      </div>
      <div className="space-y-4">
        <div>
          <p className="text-xs uppercase tracking-wide text-slate-500">{product.product_type}</p>
          <h3 className="text-lg font-semibold" style={{ color: "var(--dt-text-primary)" }}>
            {product.name}
          </h3>
          {product.description && (
            <p className="mt-1 whitespace-pre-line text-sm" style={{ color: "var(--dt-text-secondary)" }}>
              {product.description}
            </p>
          )}
          {!product.is_available && (
            <p className="mt-2 rounded-md bg-slate-100 px-3 py-2 text-sm text-slate-700">
              This product is currently unavailable and cannot be requested.
            </p>
          )}
        </div>

        {hasSizes && (
          <fieldset>
            <legend className="mb-1 text-sm font-medium">Size</legend>
            <div className="flex flex-wrap gap-2">
              {product.sizes.map((s) => {
                const ok = product.is_available && sizeAvailable(s);
                return (
                  <label
                    key={s}
                    className={`cursor-pointer rounded-md border px-3 py-1.5 text-sm focus-within:outline-2 ${
                      size === s ? "border-orange-400 bg-orange-50 font-medium" : "border-slate-300 bg-white"
                    } ${ok ? "" : "cursor-not-allowed opacity-50 line-through"}`}
                  >
                    <input
                      type="radio"
                      name={`size-${product.id}`}
                      value={s}
                      checked={size === s}
                      disabled={!ok}
                      onChange={() => onChange({ size: s, colour })}
                      className="sr-only"
                    />
                    {s}
                    {!ok && <span className="sr-only"> (unavailable)</span>}
                  </label>
                );
              })}
            </div>
          </fieldset>
        )}

        {hasColours && (
          <fieldset>
            <legend className="mb-1 text-sm font-medium">Colour</legend>
            <div className="flex flex-wrap gap-2">
              {product.colours.map((c) => {
                const ok = product.is_available && colourAvailable(c.name);
                return (
                  <label
                    key={c.name}
                    className={`flex cursor-pointer items-center gap-2 rounded-md border px-3 py-1.5 text-sm focus-within:outline-2 ${
                      colour === c.name ? "border-orange-400 bg-orange-50 font-medium" : "border-slate-300 bg-white"
                    } ${ok ? "" : "cursor-not-allowed opacity-50 line-through"}`}
                  >
                    <input
                      type="radio"
                      name={`colour-${product.id}`}
                      value={c.name}
                      checked={colour === c.name}
                      disabled={!ok}
                      onChange={() => onChange({ size, colour: c.name })}
                      className="sr-only"
                    />
                    {c.hex && (
                      <span
                        aria-hidden="true"
                        className="inline-block h-4 w-4 rounded-full border border-slate-300"
                        style={{ background: c.hex }}
                      />
                    )}
                    {c.name}
                    {!ok && <span className="sr-only"> (unavailable)</span>}
                  </label>
                );
              })}
            </div>
          </fieldset>
        )}

        {complete && (hasSizes || hasColours) && (
          <p role="status" className="text-sm">
            {chosen?.is_available ? (
              <span className="text-green-800">Selected: {variantLabel(chosen)}</span>
            ) : (
              <span className="text-red-700">This combination is not offered. Choose another option.</span>
            )}
          </p>
        )}

        {product.size_note && <p className="text-sm text-slate-600">{product.size_note}</p>}
        <MeasurementTable product={product} />
        {product.size_guide && (
          <div>
            <button
              type="button"
              onClick={() => setShowGuide((v) => !v)}
              aria-expanded={showGuide}
              className="text-sm font-medium underline-offset-2 hover:underline"
              style={{ color: "var(--dt-brand-orange)" }}
            >
              {showGuide ? "Hide size guide" : "View size guide"}
            </button>
            {showGuide && (
              <ProductImageView
                image={product.size_guide}
                alt={`${product.name} size guide`}
                className="mt-2 w-full rounded-lg border border-slate-200 !object-contain"
              />
            )}
          </div>
        )}
      </div>
    </div>
  );
}

/** The variant the current selection resolves to, if it is offered and available. */
export function resolveVariant(p: CatalogueProduct | undefined, size: string, colour: string): ProductVariant | null {
  if (!p || !p.is_available) return null;
  const v = findVariant(p, p.sizes.length ? size : "", p.colours.length ? colour : "");
  return v && v.is_available ? v : null;
}
