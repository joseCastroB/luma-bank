import { Link } from "react-router-dom";
import { Container } from "@/components/ui/Container";
import { PageHeader } from "./shared";

type Pregunta = { p: string; r: React.ReactNode };

const grupos: { titulo: string; preguntas: Pregunta[] }[] = [
  {
    titulo: "Abrir una cuenta",
    preguntas: [
      {
        p: "¿Qué necesito para abrir mi cuenta?",
        r: "Tu DNI, ser mayor de edad, un correo y una cámara para la prueba de vida. Validamos tu identidad con RENIEC y al terminar recibes tu número de cuenta.",
      },
      {
        p: "¿Cuánto cuesta?",
        r: (
          <>
            Nada: no cobramos apertura ni mantenimiento. Revisa el <Link to="/tasas">tarifario</Link> para el
            detalle de comisiones y límites.
          </>
        ),
      },
      {
        p: "¿Puedo tener cuentas en soles y en dólares?",
        r: "Sí. Desde la Banca por Internet puedes abrir cuentas de ahorro en ambas monedas; cada una gana su propia TREA.",
      },
    ],
  },
  {
    titulo: "Ingresar a la Banca por Internet",
    preguntas: [
      {
        p: "¿Cómo funciona el ingreso con mi rostro?",
        r: "Te mira la cámara, haces una breve prueba de vida y comparamos tu rostro con la huella cifrada que guardamos al registrarte. No guardamos fotos.",
      },
      {
        p: "¿Y si mi rostro no es reconocido?",
        r: "Puedes ingresar con tu contraseña y el código de 6 dígitos de tu app de autenticación. Si cambió tu apariencia, actualiza tu rostro desde Seguridad.",
      },
      {
        p: "Bloquearon mi acceso, ¿qué hago?",
        r: "El bloqueo dura 30 minutos tras varios intentos fallidos y te avisamos por correo. Si necesitas que lo levantemos antes, contacta a soporte: un supervisor debe aprobarlo.",
      },
      {
        p: "¿Por qué se cerró mi sesión?",
        r: "Por tu seguridad, la sesión se cierra tras 5 minutos sin actividad. Te avisamos 30 segundos antes.",
      },
    ],
  },
  {
    titulo: "Tarjeta y operaciones",
    preguntas: [
      {
        p: "¿Cómo congelo mi tarjeta si la pierdo o sospecho de un fraude?",
        r: "En la sección Tarjeta, pulsa «Congelar tarjeta». Rechazaremos cualquier compra hasta que la descongeles. También puedes desactivar solo las compras por internet.",
      },
      {
        p: "¿Puedo cambiar mi límite diario de consumo?",
        r: "Sí, desde la sección Tarjeta, hasta el máximo del tarifario. Las compras que lo superen se rechazan automáticamente.",
      },
      {
        p: "¿Me avisan de mis operaciones?",
        r: "Sí: por cada transferencia, conversión, compra o abono te enviamos un correo en menos de un minuto.",
      },
      {
        p: "¿Cómo obtengo una constancia de mis movimientos?",
        r: "En el detalle de tu cuenta, elige un periodo y descarga tu estado de cuenta en PDF. Cada operación también tiene su comprobante.",
      },
    ],
  },
  {
    titulo: "Reclamos",
    preguntas: [
      {
        p: "¿Cómo presento un reclamo o una queja?",
        r: (
          <>
            En nuestro <Link to="/libro-de-reclamaciones">Libro de Reclamaciones virtual</Link>. Te enviamos una
            constancia con un código y te respondemos por correo en un plazo máximo de 15 días hábiles.
          </>
        ),
      },
    ],
  },
];

export function PreguntasPage() {
  return (
    <>
      <PageHeader kicker="Ayuda" title="Preguntas frecuentes">
        Lo que más nos preguntan sobre la cuenta, el ingreso, la tarjeta y los reclamos.
      </PageHeader>
      <section className="bg-ink text-white">
        <Container className="flex flex-col gap-10 py-12 sm:py-16">
          {grupos.map((g) => (
            <div key={g.titulo} className="max-w-3xl">
              <h2 className="text-xl font-bold">{g.titulo}</h2>
              <div className="mt-4 divide-y divide-white/10 rounded-2xl border border-white/10">
                {g.preguntas.map((q) => (
                  <details key={q.p} className="group p-4 [&_a]:text-cyan [&_a]:underline">
                    <summary className="flex cursor-pointer list-none items-center justify-between gap-4 font-medium text-white">
                      {q.p}
                      <span aria-hidden className="text-cyan transition group-open:rotate-45">
                        +
                      </span>
                    </summary>
                    <p className="mt-3 text-sm leading-relaxed text-white/65">{q.r}</p>
                  </details>
                ))}
              </div>
            </div>
          ))}
        </Container>
      </section>
    </>
  );
}
