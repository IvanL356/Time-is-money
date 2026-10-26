import { test, expect } from '@playwright/test';

test.describe('Полный цикл заявки', () => {
  
  test('Клиент создает заявку, менеджер одобряет', async ({ page }) => {
    await page.goto('/login');
    await expect(page.locator('input[type="email"]')).toBeVisible();
    
    await page.fill('input[type="email"]', 'client@test.com');
    await page.fill('input[type="password"]', 'password');
    await page.click('button[type="submit"]');
    
    await page.waitForURL('**/cabinet/dashboard', { timeout: 10000 });

    await page.click('text=Продукты и калькулятор');
    await page.waitForURL('**/cabinet/products');

    await expect(page.locator('button:has-text("Подобрать кредит")')).toBeVisible();
    await page.click('button:has-text("Подобрать кредит")');
    
    await expect(page.locator('.offer').first()).toBeVisible({ timeout: 10000 });
    
    await page.locator('.offer button:has-text("Оформить")').first().click();

    await page.waitForURL('**/cabinet/applications/mock-**', { timeout: 10000 });
    await expect(page.locator('.app-header__title')).toBeVisible();

    await page.click('button:has-text("Отправить в банк")');
    await expect(page.locator('.offer-card')).toBeVisible({ timeout: 10000 });

    await page.click('button[aria-label="Выйти"]');
    await page.waitForURL('**/login');

    await page.fill('input[type="email"]', 'manager@test.com');
    await page.fill('input[type="password"]', 'password');
    await page.click('button[type="submit"]');
    
    await page.waitForURL('**/manager/queue', { timeout: 10000 });
    await expect(page.locator('.queue-table tbody tr').first()).toBeVisible();

    await page.locator('.queue-table tbody tr').first().locator('button:has-text("Открыть заявку")').click();
    await page.waitForURL('**/manager/queue/mock-**');
    
    await page.click('button:has-text("Взять в работу")');
    await page.click('button:has-text("Принять решение")');
    
    await expect(page.locator('.modal')).toBeVisible();
    
    await page.fill('textarea', 'Отличный клиент, заявка одобрена без проблем');
    await page.click('button:has-text("Подтвердить решение")');

    await page.waitForURL('**/manager/queue', { timeout: 10000 });
  });

});