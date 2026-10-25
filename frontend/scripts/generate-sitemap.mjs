import { writeFileSync } from 'node:fs'
import { resolve, dirname } from 'node:path'
import { fileURLToPath } from 'node:url'

const __dirname = dirname(fileURLToPath(import.meta.url))
const ROOT = resolve(__dirname, '..')

const PUBLIC_URL = (process.env.VITE_PUBLIC_URL || 'http://localhost:5173').replace(/\/$/, '')

const ROUTES = [
    { path: '/cabinet/dashboard', changefreq: 'weekly', priority: 1.0 },
    { path: '/cabinet/products', changefreq: 'weekly', priority: 0.9 },
    { path: '/assistant', changefreq: 'weekly', priority: 0.9 },
]

const today = new Date().toISOString().slice(0, 10)

const sitemap = `
    <?xml version="1.0" encoding="UTF-8"?>
        <urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
        ${ROUTES.map((r) => `
            <url>
                <loc>${PUBLIC_URL}${r.path}</loc>
                <lastmod>${today}</lastmod>
                <changefreq>${r.changefreq}</changefreq>
                <priority>${r.priority.toFixed(1)}</priority>
            </url>`,
        ).join('\n')}
    </urlset>
`

const robots = `User-agent: *
Allow: /
Disallow: /api/
Disallow: /cabinet/private/

Sitemap: ${PUBLIC_URL}/sitemap.xml
`

writeFileSync(resolve(ROOT, 'public/sitemap.xml'), sitemap, 'utf8')
writeFileSync(resolve(ROOT, 'public/robots.txt'), robots, 'utf8')

console.log(`✓ sitemap.xml + robots.txt → ${PUBLIC_URL}`)