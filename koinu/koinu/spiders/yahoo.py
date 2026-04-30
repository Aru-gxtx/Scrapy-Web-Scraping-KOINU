import scrapy
import json
import re
from urllib.parse import urldefrag, urlsplit, urlunsplit, parse_qs, urlencode

from koinu.items import KoinuItem


class YahooSpider(scrapy.Spider):
    name = "yahoo"
    allowed_domains = ["store.shopping.yahoo.co.jp", "shopping.geocities.jp"]
    start_urls = [
        "https://store.shopping.yahoo.co.jp/cosmo-style/",
        "https://store.shopping.yahoo.co.jp/cosmo-style/search.html",
    ]
    product_path_prefix = "/cosmo-style/"
    # ページネーションを深くまで追えるよう制限を緩和
    max_navigation_depth = 100

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._seen_product_urls = set()
        self._seen_nav_urls = set()

    def parse(self, response):
        page_depth = response.meta.get("page_depth", 0)

        # 1. バナー画像などからの特定遷移ルート
        target_image_keywords = [
            "kimuraglass_616-396.jpg",
            "yoshitani640.jpg"
        ]
        for keyword in target_image_keywords:
            target_hrefs = response.xpath(f"//a[img[contains(@src, '{keyword}')]]/@href").getall()
            for href in target_hrefs:
                next_url = response.urljoin(href)
                clean_nav_url = self.canonicalize_nav_url(next_url)
                if clean_nav_url not in self._seen_nav_urls:
                    self._seen_nav_urls.add(clean_nav_url)
                    yield response.follow(clean_nav_url, callback=self.parse, meta={"page_depth": page_depth + 1}, priority=10, dont_filter=True)

        # 2. 現在のページに存在する商品の抽出
        for product_url in self.extract_product_urls(response):
            if product_url in self._seen_product_urls:
                continue
            self._seen_product_urls.add(product_url)
            yield response.follow(
                product_url,
                callback=self.parse_product,
                cb_kwargs={"source_url": response.url},
                priority=20,
                dont_filter=True,
            )

        if page_depth >= self.max_navigation_depth:
            return

        # 3. ページネーション（次ページ）の取得と自動計算
        # a. HTML標準のNextタグがあれば追跡
        for next_href in response.css('link[rel="next"]::attr(href), link[rel="next"]::attr(href)').getall():
            next_url = response.urljoin(next_href)
            clean_nav_url = self.canonicalize_nav_url(next_url)
            if clean_nav_url not in self._seen_nav_urls:
                self._seen_nav_urls.add(clean_nav_url)
                yield response.follow(clean_nav_url, callback=self.parse, meta={"page_depth": page_depth + 1}, dont_filter=True)
                
        # b. Yahoo特有のページネーションロジック（合計件数から手動で ?b=xxx を生成して追跡）
        total_items_str = response.css(".PaginationItemCount__countTotal::text, .PaginationItemCount__countTotal *::text").re_first(r"([0-9,]+)")
        if total_items_str:
            total_items = int(total_items_str.replace(",", ""))
            # Yahooショッピングは通常1ページ120件表示（次ページは ?b=121, ?b=241...）
            for offset in range(121, total_items + 1, 120):
                parsed = urlsplit(response.url)
                query_args = parse_qs(parsed.query)
                query_args['b'] = [str(offset)]
                # ページネーション用のパラメータを付与して新しいURLを生成
                new_query = urlencode(query_args, doseq=True)
                next_url = urlunsplit((parsed.scheme, parsed.netloc, parsed.path, new_query, ""))
                
                clean_nav_url = self.canonicalize_nav_url(next_url)
                if clean_nav_url not in self._seen_nav_urls:
                    self._seen_nav_urls.add(clean_nav_url)
                    yield response.follow(clean_nav_url, callback=self.parse, meta={"page_depth": page_depth + 1}, dont_filter=True)

        # 4. その他 通常のページ遷移（リンク探索）
        for href in response.css("a::attr(href)").getall():
            next_url = response.urljoin(href)
            clean_nav_url = self.canonicalize_nav_url(next_url)
            if self.should_follow_navigation(clean_nav_url):
                if clean_nav_url not in self._seen_nav_urls:
                    self._seen_nav_urls.add(clean_nav_url)
                    yield response.follow(clean_nav_url, callback=self.parse, meta={"page_depth": page_depth + 1}, dont_filter=True)

    def extract_product_urls(self, response):
        selectors = [
            "td.kadomaru a[href]::attr(href)",
            "li.LoopList__item a.styles_hotItemLink__NHdtR::attr(href)",
            "li.styles_rankingItem__36vQT a.styles_rankingLink__coqRM::attr(href)",
            "a[class*='SearchResultItem__detailLink']::attr(href)",
            "a[class*='SearchResultItemImageLink__link']::attr(href)",
            "a[href*='store.shopping.yahoo.co.jp/cosmo-style/'][href*='.html']::attr(href)",
        ]

        urls = []
        for selector in selectors:
            urls.extend(response.css(selector).getall())

        normalized = []
        for href in urls:
            absolute = response.urljoin(href)
            canonical = self.canonicalize_product_url(absolute)
            if self.is_product_url(canonical):
                normalized.append(canonical)

        for match in re.findall(r"https://store\.shopping\.yahoo\.co\.jp/cosmo-style/[a-zA-Z0-9\-]+\.html", response.text):
            canonical = self.canonicalize_product_url(match)
            if self.is_product_url(canonical):
                normalized.append(canonical)

        for product_id in re.findall(r'"sellerManagedItemId":"([a-zA-Z0-9\-]+)"', response.text):
            candidate = f"https://store.shopping.yahoo.co.jp/cosmo-style/{product_id}.html"
            canonical = self.canonicalize_product_url(candidate)
            if self.is_product_url(canonical):
                normalized.append(canonical)

        for product_id in re.findall(r'"srid":"([a-zA-Z0-9\-]+)"', response.text):
            candidate = f"https://store.shopping.yahoo.co.jp/cosmo-style/{product_id}.html"
            canonical = self.canonicalize_product_url(candidate)
            if self.is_product_url(canonical):
                normalized.append(canonical)

        for product_id in re.findall(r'"itemcode":"([a-zA-Z0-9\-]+)"', response.text):
            candidate = f"https://store.shopping.yahoo.co.jp/cosmo-style/{product_id}.html"
            canonical = self.canonicalize_product_url(candidate)
            if self.is_product_url(canonical):
                normalized.append(canonical)

        return normalized

    def should_follow_navigation(self, url):
        canonical = self.canonicalize_nav_url(url)
        
        valid_domains = (
            "https://store.shopping.yahoo.co.jp",
            "https://shopping.geocities.jp"
        )
        if not canonical.startswith(valid_domains):
            return False

        parsed = urlsplit(canonical)
        if not parsed.path.startswith(self.product_path_prefix):
            return False

        blocked_keywords = ("/cart", "/login", "/help", "/notice")
        return not any(keyword in parsed.path for keyword in blocked_keywords)

    def is_product_url(self, url):
        parsed = urlsplit(url)
        if parsed.netloc != "store.shopping.yahoo.co.jp":
            return False
        if not parsed.path.startswith(self.product_path_prefix):
            return False
        if not parsed.path.endswith(".html"):
            return False

        slug = parsed.path.rsplit("/", 1)[-1]
        if not slug or slug == ".html" or slug == "search.html":
            return False
            
        return True

    def canonicalize_product_url(self, url):
        """商品URL用：クエリパラメータを削除して純粋な商品IDベースで重複排除する"""
        clean_url, _fragment = urldefrag(url)
        parsed = urlsplit(clean_url)
        return urlunsplit((parsed.scheme, parsed.netloc, parsed.path, "", ""))

    def canonicalize_nav_url(self, url):
        """回遊URL用：ページネーション等の重要なクエリパラメータを残す"""
        clean_url, _fragment = urldefrag(url)
        parsed = urlsplit(clean_url)
        
        query_args = parse_qs(parsed.query)
        keep_params = {}
        # ページネーション(b, page)、検索キーワード(p)、カテゴリID(strcid)、ブランドID(brandid)を保持
        for k in ('b', 'page', 'p', 'strcid', 'brandid', 'view'):
            if k in query_args:
                keep_params[k] = query_args[k][0]
                
        new_query = urlencode(keep_params)
        return urlunsplit((parsed.scheme, parsed.netloc, parsed.path, new_query, ""))

    def parse_product(self, response, source_url):
        next_item = self.extract_next_item_data(response)
        if not self.is_product_detail_page(response, next_item):
            return

        image_urls = self.extract_image_urls(response, next_item)

        item = KoinuItem()
        item["source_url"] = source_url
        item["product_url"] = self.canonicalize_product_url(response.url)
        item["product_id"] = self.extract_product_id(item["product_url"])

        item["title"] = self.extract_title(response, next_item)
        item["price"] = self.extract_price(response, next_item)
        item["currency"] = response.css("meta[property='product:price:currency']::attr(content)").get(default="JPY")

        item["image_urls"] = image_urls
        item["overview"] = self.extract_overview(response, next_item)
        item["specs"] = self.extract_specs(response, next_item)
        item["categories"] = response.css("a[href*='/category/']::text").getall()
        item["scraped_at"] = response.headers.get("Date", b"").decode("utf-8", errors="ignore")
        yield item

    def is_product_detail_page(self, response, next_item=None):
        if next_item:
            return True

        og_type = response.css("meta[property='og:type']::attr(content)").get(default="").strip().lower()
        if og_type == "product":
            return True

        return bool(
            response.css("meta[property='product:price:amount']::attr(content)").get()
            or response.css("meta[itemprop='price']::attr(content)").get()
        )

    def extract_next_item_data(self, response):
        raw = response.css("script#__NEXT_DATA__::text").get()
        if not raw:
            return None

        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            return None

        queries = (
            data.get("props", {})
            .get("pageProps", {})
            .get("dehydratedState", {})
            .get("queries", [])
        )

        for query in queries:
            item = (
                query.get("state", {})
                .get("data", {})
                .get("itemData", {})
                .get("item")
            )
            if item:
                return item

        return None

    def extract_title(self, response, next_item=None):
        if next_item and next_item.get("name"):
            return next_item.get("name")

        return (
            response.css("meta[property='og:title']::attr(content)").get()
            or response.css("h1::text").get()
            or response.css("title::text").get()
        )

    def extract_price(self, response, next_item=None):
        if next_item:
            for key in ("applicablePrice", "regularPrice", "bargainPrice", "originalPrice"):
                value = next_item.get(key)
                if value is not None:
                    return str(value)

        price = (
            response.css("meta[property='product:price:amount']::attr(content)").get()
            or response.css("meta[itemprop='price']::attr(content)").get()
            or response.css("meta[name='twitter:data1']::attr(content)").get()
        )
        if not price:
            price_text = response.css("[class*='price']::text").re_first(r"([0-9,]+)")
            return price_text.replace(",", "") if price_text else None
        return price.replace(",", "")

    def extract_image_urls(self, response, next_item=None):
        urls = set()

        if next_item:
            images = next_item.get("images", {}).get("displayItemImageList", [])
            for image in images:
                src = image.get("src")
                if src:
                    urls.add(src)

        og_image = response.css("meta[property='og:image']::attr(content)").get()
        if og_image:
            urls.add(og_image)

        for src in response.css("img::attr(src)").getall():
            absolute = response.urljoin(src)
            if "item-shopping.c.yimg.jp" in absolute:
                urls.add(absolute)

        return sorted(urls)

    def extract_overview(self, response, next_item=None):
        if next_item:
            overview_parts = []
            if next_item.get("metaDescription"):
                overview_parts.append(next_item["metaDescription"])
            if next_item.get("information"):
                overview_parts.append(next_item["information"])
            if overview_parts:
                text = " ".join(overview_parts)
                return text.replace("<br>", " ").replace("&lt;br&gt;", " ").strip()

        description = response.css("meta[name='description']::attr(content)").get()
        if description:
            return description.replace("<br>", " ").replace("&lt;br&gt;", " ").strip()

        overview_text = response.css("[class*='description'] ::text, [class*='overview'] ::text").getall()
        cleaned = [text.strip() for text in overview_text if text.strip()]
        return " ".join(cleaned) if cleaned else None

    def extract_specs(self, response, next_item=None):
        specs = {}

        if next_item and next_item.get("freeSpaceSmartPhone"):
            html_fragment = next_item["freeSpaceSmartPhone"]
            fragment_selector = scrapy.Selector(text=html_fragment)
            for row in fragment_selector.css("table tr"):
                key = row.css("td:first-child::text").xpath("normalize-space(.)").get()
                value_parts = row.css("td:last-child ::text").getall()
                value = " ".join(part.strip() for part in value_parts if part.strip())
                if key and value:
                    specs[key.strip()] = value

            if specs:
                return specs

        for row in response.css("table tr"):
            key = row.css("th::text, td:first-child::text").get()
            values = row.css("td::text").getall()
            if key and len(values) >= 2:
                specs[key.strip()] = " ".join(v.strip() for v in values[1:] if v.strip())

        if specs:
            return specs

        # Fallback for bullet-like details often present in description blocks.
        description = response.css("meta[property='og:description']::attr(content)").get(default="")
        lines = [line.strip(" ・-\t\r\n") for line in description.replace("<br>", "\n").replace("&lt;br&gt;", "\n").split("\n")]
        specs_lines = [line for line in lines if line and ("サイズ" in line or "材質" in line or "重量" in line or "生産国" in line)]
        return specs_lines if specs_lines else None

    def extract_product_id(self, product_url):
        slug = urlsplit(product_url).path.rsplit("/", 1)[-1]
        return slug.replace(".html", "")