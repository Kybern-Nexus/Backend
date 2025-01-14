def check_many_items(product_details):
    if "data" in product_details and len(product_details["data"]) > 0:
        for item in product_details["data"]:
            # Check stock and update product_status accordingly
            if item["stock"] <= 0:
                item["product_status"] = "unavailable"
            elif item["stock"] <= 5:
                item["product_status"] = "limited"
        return product_details
    else:
        return {"message": "No products found"}


def check_single_list(product_details):
    if product_details["data"][0]["stock"] <= 0:
        product_details["data"][0]["product_status"] = "unavailable"
    if product_details["data"][0]["stock"] <= 5:
        product_details["data"][0]["product_status"] = "limited"
    return product_details

product = {
  "name": "string",
  "image_url": "https://example.com/",
  "description": "string",
  "price": 0,
  "stock": 6,
  "category": "string",
  "product_status": "available"
}

# result = check_stock_availability(product_details=product)
# print(result)
