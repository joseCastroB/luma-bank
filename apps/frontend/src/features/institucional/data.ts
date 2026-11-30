/** Datos compartidos del sitio institucional (sin componentes, por fast refresh). */
import { useEffect, useState } from "react";
import { getPublicRates, type PublicRates } from "@/lib/api";

/** Aviso obligatorio: Luma Bank no es una entidad financiera real. */
export const AVISO_ACADEMICO =
  "Luma Bank es un proyecto académico del curso Integrador II: Software (UTP). No es una entidad " +
  "del sistema financiero ni está supervisada por la SBS; las cuentas y operaciones son simuladas.";

export function usePublicRates() {
  const [rates, setRates] = useState<PublicRates | null>(null);
  const [error, setError] = useState(false);
  useEffect(() => {
    getPublicRates()
      .then(setRates)
      .catch(() => setError(true));
  }, []);
  return { rates, error };
}
