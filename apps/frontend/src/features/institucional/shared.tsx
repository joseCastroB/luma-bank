import type { ReactNode } from "react";
import { Container } from "@/components/ui/Container";

/** Cabecera común de las páginas institucionales. */
export function PageHeader({ kicker, title, children }: { kicker: string; title: string; children?: ReactNode }) {
  return (
    <section className="relative overflow-hidden bg-charcoal text-white">
      <div className="pointer-events-none absolute -right-40 -top-40 h-80 w-80 rounded-full bg-cyan/15 blur-3xl" />
      <Container className="relative py-14 sm:py-20">
        <p className="text-xs font-semibold uppercase tracking-[0.16em] text-cyan">{kicker}</p>
        <h1 className="mt-3 text-4xl font-extrabold tracking-tight sm:text-5xl">{title}</h1>
        {children && <div className="mt-4 max-w-2xl text-lg text-white/65">{children}</div>}
      </Container>
    </section>
  );
}

/** Cuerpo de las páginas de texto (legales, nosotros). */
export function Prose({ children }: { children: ReactNode }) {
  return (
    <section className="bg-ink text-white">
      <Container className="py-12 sm:py-16">
        <div className="max-w-3xl space-y-6 text-[15px] leading-relaxed text-white/75 [&_h2]:mt-10 [&_h2]:text-xl [&_h2]:font-bold [&_h2]:text-white [&_a]:text-cyan [&_a]:underline [&_li]:ml-5 [&_li]:list-disc [&_strong]:text-white">
          {children}
        </div>
      </Container>
    </section>
  );
}
