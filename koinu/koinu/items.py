# Define here the models for your scraped items
#
# See documentation in:
# https://docs.scrapy.org/en/latest/topics/items.html

import scrapy


class KoinuItem(scrapy.Item):
    source_url = scrapy.Field()
    product_url = scrapy.Field()
    product_id = scrapy.Field()

    title = scrapy.Field()
    price = scrapy.Field()
    currency = scrapy.Field()

    image_urls = scrapy.Field()
    overview = scrapy.Field()
    specs = scrapy.Field()

    categories = scrapy.Field()
    scraped_at = scrapy.Field()
