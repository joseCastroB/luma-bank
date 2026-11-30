import { Link } from "react-router-dom";
import { Container } from "@/components/ui/Container";
import { Logo } from "@/components/ui/Logo";
import { AVISO_ACADEMICO } from "@/features/institucional/data";

const columnas = [
  {
    titulo: "Luma Bank",
    enlaces: [
      { to: "/nosotros", label: "Nosotros" },
      { to: "/nosotros#seguridad", label: "Seguridad" },
      { to: "/tasas", label: "Tasas y tarifario" },
    ],
  },
  {
    titulo: "Ayuda",
    enlaces: [
      { to: "/preguntas-frecuentes", label: "Preguntas frecuentes" },
      { to: "/estado", label: "Estado del servicio" },
      { to: "/libro-de-reclamaciones", label: "Libro de Reclamaciones" },
    ],
  },
  {
    titulo: "Legal",
    enlaces: [
      { to: "/terminos", label: "Términos y condiciones" },
      { to: "/privacidad", label: "Política de privacidad" },
    ],
  },
];

export function Footer() {
  return (
    <footer className="border-t border-white/5 bg-ink text-white/60">
      <Container className="grid gap-10 py-12 sm:grid-cols-2 lg:grid-cols-[1.5fr_1fr_1fr_1fr]">
        <div>
          <span className="text-white">
            <Logo />
          </span>
          <p className="mt-4 max-w-xs text-sm">Banca 100% digital: tu cuenta, tu tarjeta y tus operaciones en la web.</p>
        </div>
        {columnas.map((c) => (
          <nav key={c.titulo} aria-label={c.titulo}>
            <h2 className="text-sm font-semibold text-white">{c.titulo}</h2>
            <ul className="mt-3 space-y-2 text-sm">
              {c.enlaces.map((e) => (
                <li key={e.to}>
                  <Link to={e.to} className="transition hover:text-white">
                    {e.label}
                  </Link>
                </li>
              ))}
            </ul>
          </nav>
        ))}
      </Container>
      <Container className="flex flex-col gap-2 border-t border-white/5 py-6 text-xs sm:flex-row sm:justify-between">
        <p>© {new Date().getFullYear()} Luma Bank.</p>
        <p className="max-w-2xl sm:text-right">{AVISO_ACADEMICO}</p>
      </Container>
    </footer>
  );
}
