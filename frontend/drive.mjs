import { chromium } from 'playwright'

const planPdf = 'C:\\Users\\virinchi.a\\skyframe\\samples\\PLAN-Model.pdf'
const sectionPdf = 'C:\\Users\\virinchi.a\\skyframe\\samples\\SECTION -Model.pdf'

const browser = await chromium.launch({ args: ['--no-sandbox'] })
const page = await browser.newPage({ viewport: { width: 1440, height: 900 } })

const errors = []
page.on('console', (msg) => { if (msg.type() === 'error') errors.push(msg.text()) })
page.on('pageerror', (err) => errors.push(String(err)))

await page.goto('http://localhost:5173', { waitUntil: 'domcontentloaded' })
await page.waitForSelector('text=Import Drawings', { timeout: 15000 })

const fileInputs = await page.locator('input[type=file]').all()
await fileInputs[0].setInputFiles(planPdf)
await fileInputs[1].setInputFiles(sectionPdf)
await page.click('button:has-text("Import Drawings")')

await page.waitForSelector('text=Renderer', { timeout: 30000 })
await page.waitForTimeout(1500)
await page.screenshot({ path: 'screenshots/01-loaded.png' })
console.log('model loaded, screenshot taken')

// Compute the envelope report
await page.click('button:has-text("Compute Takeoff")')
await page.waitForSelector('text=Total Material Required', { timeout: 15000 })
await page.waitForTimeout(300)
await page.screenshot({ path: 'screenshots/02-report.png' })
console.log('envelope report computed, screenshot taken')

// Top-down view to sanity-check the 4-sided footprint
await page.click('button:has-text("Top")')
await page.waitForTimeout(500)
await page.screenshot({ path: 'screenshots/03-top-view.png' })
console.log('top view screenshot taken')

console.log('console errors:', errors.length ? errors : 'none')
await browser.close()
