import type { Card } from "@/lib/api";
import { currencyName } from "@/lib/money";

/** Frente de la tarjeta. Solo se muestran los últimos 4 dígitos: el número completo no se guarda. */
export function VirtualCard({ card }: { card: Card }) {
  const inactive = card.status !== "active";
  return (
    <div
      className={
        "relative aspect-[1.586] w-full max-w-sm overflow-hidden rounded-2xl border p-5 text-white " +
        "bg-gradient-to-br from-slate via-charcoal to-ink transition " +
        (inactive ? "border-white/10 grayscale" : "border-cyan/30")
      }
      aria-label={`Tarjeta ${card.brand} terminada en ${card.last4}, ${card.status_label}`}
      role="img"
    >
      <div className="absolute -right-16 -top-16 h-48 w-48 rounded-full bg-cyan/10 blur-2xl" aria-hidden />
      <div className="relative flex h-full flex-col justify-between">
        <div className="flex items-start justify-between">
          <div>
            <p className="text-sm font-bold tracking-wide">Luma Bank</p>
            <p className="text-xs text-white/60">Débito virtual · {currencyName(card.currency)}</p>
          </div>
          <span className="text-lg font-black italic tracking-tight">{card.brand.toUpperCase()}</span>
        </div>

        <p className="font-mono text-lg tracking-[0.2em] sm:text-xl">
          •••• •••• •••• {card.last4}
        </p>

        <div className="flex items-end justify-between gap-4 text-xs">
          <div className="min-w-0">
            <p className="text-white/50">Titular</p>
            <p className="truncate font-medium uppercase">{card.holder_name}</p>
          </div>
          <div className="text-right">
            <p className="text-white/50">Vence</p>
            <p className="font-mono font-medium">{card.expiry}</p>
          </div>
        </div>
      </div>

      {inactive && (
        <div className="absolute inset-0 flex items-center justify-center bg-ink/55">
          <span className="rounded-full border border-cyan/50 bg-ink/80 px-4 py-1.5 text-sm font-semibold uppercase tracking-wider text-cyan">
            {card.status_label}
          </span>
        </div>
      )}
    </div>
  );
}
