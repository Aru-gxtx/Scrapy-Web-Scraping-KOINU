import scrapy


class RakutenSpider(scrapy.Spider):
    name = "rakuten"
    allowed_domains = [
        "www.rakuten.co.jp",
        "item.rakuten.co.jp",
        "r.r10s.jp",
        "shop.r10s.jp",
    ]
    start_urls = [
        "https://www.rakuten.co.jp/kitchen-market/",
        "https://www.rakuten.co.jp/cosmo-style/",
    ]

    def parse(self, response):
        # collect product links from known widget anchors and any anchor pointing to item.rakuten.co.jp
        links = set()
        for href in response.css('a.link--2vpjd::attr(href)').getall():
            if href:
                links.add(response.urljoin(href))

        for href in response.xpath('//a[contains(@href, "item.rakuten.co.jp")]/@href').getall():
            if href:
                links.add(response.urljoin(href))

        # fallback: any anchor with '/item.rakuten.co.jp' substring
        for href in response.css('a::attr(href)').re(r'.*item\.rakuten\.co\.jp.*'):
            links.add(response.urljoin(href))

        for url in links:
            yield scrapy.Request(url, callback=self.parse_product)

    def parse_product(self, response):
        title = (
            response.xpath('//meta[@property="og:title"]/@content').get()
            or response.css('title::text').get()
        )
        description = (
            response.xpath('//meta[@property="og:description"]/@content').get()
            or response.css('meta[name="description"]::attr(content)').get()
        )

        og_image = response.xpath('//meta[@property="og:image"]/@content').get()

        # Price: try common price/value selectors, keep digits and commas
        price_text = response.xpath('//*[contains(@class, "price") or contains(@class, "value")]/text()').re_first(r'[\d,]+')
        price = price_text.replace(',', '') if price_text else None

        # Images: include og:image and reasonable <img> srcs (image host patterns)
        images = []
        if og_image:
            images.append(response.urljoin(og_image))
        for src in response.css('img::attr(src)').getall():
            if not src:
                continue
            src = response.urljoin(src)
            # include images from Rakuten image hosts or the same site
            if any(domain in src for domain in ('r10s.jp', 'item.rakuten.co.jp', 'shop.r10s.jp')):
                if src not in images:
                    images.append(src)

        # Specs: try to extract table rows (th/td) and dl dt/dd pairs
        specs = {}
        for table in response.css('table'):
            for row in table.xpath('.//tr'):
                key = row.xpath('normalize-space(.//th/text())').get()
                if not key:
                    key = row.xpath('normalize-space(.//td[1]/text())').get()
                val = row.xpath('normalize-space(.//td[2]/text())').get()
                if key and val:
                    specs[key] = val

        dts = response.css('dl dt')
        dds = response.css('dl dd')
        if dts and dds and len(dts) == len(dds):
            for dt, dd in zip(dts, dds):
                k = dt.xpath('string(.)').get().strip()
                v = dd.xpath('string(.)').get().strip()
                if k:
                    specs[k] = v

        yield {
            'url': response.url,
            'title': title.strip() if title else None,
            'description': description.strip() if description else None,
            'price': price,
            'images': images,
            'specs': specs,
        }
