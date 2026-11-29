"use client";

import { AuthenticatedImage } from "@/components/ui/AuthenticatedImage";

const ITEM_ICONS: Record<string, string> = {
  branded_merchandise: "👕",
  gift_voucher: "🎁",
  gift_hamper: "🧺",
  wellness_pack: "🌿",
  other: "📦",
};

function categoryIcon(itemKey: string): string {
  return ITEM_ICONS[itemKey] ?? ITEM_ICONS.other;
}

interface MerchandiseItemImageProps {
  itemKey: string;
  thumbnailUrl?: string | null;
  className?: string;
  iconSize?: string;
}

export function MerchandiseItemImage({
  itemKey,
  thumbnailUrl,
  className = "h-14 w-14 rounded-lg",
  iconSize = "text-2xl",
}: MerchandiseItemImageProps) {
  const iconFallback = (
    <div className={`${className} bg-slate-100 flex items-center justify-center`}>
      <span className={iconSize}>{categoryIcon(itemKey)}</span>
    </div>
  );
  if (thumbnailUrl) {
    return (
      <AuthenticatedImage
        src={thumbnailUrl}
        alt=""
        className={`${className} object-cover`}
        fallback={iconFallback}
      />
    );
  }
  return iconFallback;
}
