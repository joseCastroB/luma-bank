/** Ayudas para las pruebas del panel administrativo (admin de Django). */
import { expect, type Page } from "@playwright/test";
import { CLAVE, PANEL_URL } from "./datos";

export async function entrar(page: Page, correo: string) {
  await page.context().clearCookies();
  await page.goto(`${PANEL_URL}login/`);
  await page.locator("#id_username").fill(correo);
  await page.locator("#id_password").fill(CLAVE);
  await page.locator('input[type="submit"]').click();
  await expect(page.getByRole("heading", { name: "Funciones disponibles para tu rol" })).toBeVisible();
}

/** Acciones masivas que el panel ofrece en la lista actual (vacío si no hay ninguna). */
export async function acciones(page: Page): Promise<string[]> {
  const selector = page.locator('select[name="action"]');
  if ((await selector.count()) === 0) return [];
  return selector.locator("option").evaluateAll((opciones) =>
    opciones.map((o) => (o as HTMLOptionElement).value),
  );
}
