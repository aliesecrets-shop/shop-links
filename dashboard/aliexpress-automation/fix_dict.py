import codecs

content = codecs.open('app_main.py', 'r', 'utf-8').read()

old_dict = """              translations = {
                  "מחיר מקורי": "Original Price",
                  "מחיר סופי": "Sale Price",
                  "מחיר": "Price",
                  "הנחה": "Discount",
                  "לרכישה באליאקספרס": "Buy on AliExpress",
                  "לרכישה": "Buy Here",
              }"""

new_dict = """              translations = {
                  "מחיר מקורי": "Original Price",
                  "מחיר סופי": "Sale Price",
                  "מחיר": "Price",
                  "הנחה": "Discount",
                  "לרכישה באליאקספרס": "Buy on AliExpress",
                  "לרכישה": "Buy Here",
                  "קוד פריט": "Code",
                  "קישור ישיר": "Direct Link",
                  "לכל המבצעים שלנו": "View all deals on our site",
              }"""

if old_dict in content:
    content = content.replace(old_dict, new_dict)
    codecs.open('app_main.py', 'w', 'utf-8').write(content)
    print("Fixed app_main.py successfully.")
else:
    print("Could not find old_dict in app_main.py.")
