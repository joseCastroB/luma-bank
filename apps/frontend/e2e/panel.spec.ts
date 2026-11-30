import { expect, test, type Page } from "@playwright/test";
import { AUDITOR, CLAVE, CLIENTE_PANEL, PANEL_URL, SOPORTE, SUPERVISOR } from "./datos";

async function entrar(page: Page, correo: string) {
  await page.context().clearCookies();
  await page.goto(`${PANEL_URL}login/`);
  await page.locator("#id_username").fill(correo);
  await page.locator("#id_password").fill(CLAVE);
  await page.locator('input[type="submit"]').click();
  await expect(page.getByRole("heading", { name: "Funciones disponibles para tu rol" })).toBeVisible();
}

async function acciones(page: Page): Promise<string[]> {
  const selector = page.locator('select[name="action"]');
  if ((await selector.count()) === 0) return [];
  return selector.locator("option").evaluateAll((opciones) =>
    opciones.map((o) => (o as HTMLOptionElement).value),
  );
}

// Un solo caso: cada paso depende del anterior (propone soporte, aprueba supervisor, revisa auditor).
test("CP-F41 cuatro ojos: soporte propone, supervisor aprueba y queda en la bitácora", async ({ page }) => {
  // Tres inicios de sesión y cuatro etapas: más que el límite por defecto de una prueba.
  test.setTimeout(90_000);

  await test.step("soporte solo ve sus funciones y no puede aprobar", async () => {
    await entrar(page, SOPORTE);
    await expect(page.getByRole("link", { name: "Solicitudes administrativas" }).first()).toBeVisible();
    await expect(page.getByRole("link", { name: /bitácora de auditoría/i })).toHaveCount(0);
    await page.goto(`${PANEL_URL}backoffice/adminrequest/`);
    expect(await acciones(page)).not.toContain("aprobar");
  });

  await test.step("soporte propone desbloquear al cliente", async () => {
    await page.goto(`${PANEL_URL}backoffice/adminrequest/add/`);
    await page.locator("#id_action").selectOption("unlock_access");
    // El cliente se elige con el autocompletado de Django (select2).
    await page.locator(".field-client .select2-selection").click();
    await page.locator(".select2-container--open .select2-search__field").fill("e2e.panel");
    await page.locator(".select2-results__option", { hasText: CLIENTE_PANEL }).click();
    await page.locator("#id_reason").fill("El cliente llamó a soporte y validó su identidad.");
    await page.locator('input[name="_save"]').click();
    await expect(page.locator(".messagelist")).toContainText(/agregad[oa] correctamente/);
    const fila = page.locator("#result_list tbody tr", { hasText: CLIENTE_PANEL });
    await expect(fila).toContainText("pendiente");
  });

  await test.step("supervisor aprueba y la acción se ejecuta", async () => {
    await entrar(page, SUPERVISOR);
    await page.goto(`${PANEL_URL}backoffice/adminrequest/?status__exact=pending`);
    expect(await acciones(page)).toContain("aprobar");
    const fila = page.locator("#result_list tbody tr", { hasText: CLIENTE_PANEL });
    await fila.locator('input[name="_selected_action"]').check();
    await page.locator('select[name="action"]').selectOption("aprobar");
    await page.locator('button[name="index"]').click();
    await expect(page.locator(".messagelist")).toContainText("Solicitudes aprobadas: 1.");
  });

  await test.step("el auditor ve la acción en la bitácora, sin poder cambiarla", async () => {
    await entrar(page, AUDITOR);
    await page.goto(`${PANEL_URL}accounts/auditlog/?action=account.unlock`);
    await expect(page.locator("#result_list tbody tr").first()).toContainText("account.unlock");
    await expect(page.getByRole("link", { name: /añadir|agregar/i })).toHaveCount(0);
    await page.goto(`${PANEL_URL}backoffice/adminrequest/add/`);
    await expect(page.locator("body")).toContainText(/403|Prohibido|Forbidden/);
  });
});
