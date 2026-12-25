import os
from pathlib import Path
from db_manager import get_recent_products

def generate_shop_html(repo_path: str, limit: int = 200):
    """
    Reads recent products from the database and generates a mobile-friendly 
    index.html file in the specified GitHub repository path.
    """
    products = get_recent_products(limit=limit)
    
    html = """
    <!DOCTYPE html>
    <html lang="en">
    <head>
        <meta charset="UTF-8">
        <meta name="viewport" content="width=device-width, initial-scale=1.0">
        <meta name="referrer" content="no-referrer">
        <title>Our Latest Deals</title>
        <style>
            body { font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif; margin: 0; padding: 0; background-color: #f8f9fa; }
            header { background-color: #fff; padding: 15px 20px; text-align: center; box-shadow: 0 2px 4px rgba(0,0,0,0.1); position: sticky; top: 0; z-index: 100;}
            h1 { margin: 0; font-size: 1.5rem; color: #333; }
            .search-container { margin-top: 10px; }
            #searchInput { width: 100%; max-width: 400px; padding: 10px; border: 1px solid #ccc; border-radius: 20px; font-size: 16px; outline: none; box-sizing: border-box; }
            .grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(150px, 1fr)); gap: 10px; padding: 10px; max-width: 1200px; margin: 0 auto; }
            .card { background: #fff; border-radius: 8px; overflow: hidden; box-shadow: 0 1px 3px rgba(0,0,0,0.1); text-decoration: none; color: inherit; display: flex; flex-direction: column; }
            .card img { width: 100%; aspect-ratio: 1; object-fit: cover; }
            .card-content { padding: 10px; display: flex; flex-direction: column; flex-grow: 1; justify-content: space-between;}
            .title { font-size: 14px; margin: 0 0 5px 0; color: #555; display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; }
            .price-row { display: flex; justify-content: space-between; align-items: center; margin-bottom: 5px; }
            .price { font-weight: bold; color: #e53935; font-size: 16px; }
            .code { background: #eee; padding: 3px 6px; border-radius: 4px; font-size: 12px; font-weight: bold; color: #333; }
            .buy-btn { background: #ff4747; color: white; text-align: center; padding: 8px; border-radius: 4px; font-weight: bold; font-size: 14px; margin-top: auto; }
            
            /* Responsive tweaks */
            @media (min-width: 768px) {
                .grid { grid-template-columns: repeat(auto-fill, minmax(200px, 1fr)); gap: 20px; padding: 20px;}
            }
        </style>
    </head>
    <body>

    <header>
        <img src="logo.png" alt="Ali Secrets" style="height: 60px; max-width: 100%; display: block; margin: 0 auto;">
        <h1 style="margin: 10px 0 0 0; font-size: 1.5rem; color: #333;">ALI Secrets shop</h1>
        <div class="search-container">
            <input type="text" id="searchInput" placeholder="🔍 Search by Code (e.g. 104) or Name..." onkeyup="filterProducts()">
        </div>
    </header>

    <div class="grid" id="productGrid">
    """

    for p in products:
        # Default fallback if price/image is missing
        price = f"${p.price}" if p.price else "Check link"
        image = p.image_url if p.image_url else ""
        link = p.affiliate_link if p.affiliate_link else "#"
        code = p.id
        title = p.title.replace('"', '&quot;') if p.title else "Product"

        html += f"""
        <a href="{link}" target="_blank" class="card" data-code="{code}" data-title="{title.lower()}">
            <img src="{image}" alt="Product Image" loading="lazy" onerror="this.src='https://placehold.co/400x400?text=No+Image'">
            <div class="card-content">
                <p class="title">{title}</p>
                <div class="price-row">
                    <span class="price">{price}</span>
                    <span class="code">Code: {code}</span>
                </div>
                <div class="buy-btn">Buy Now</div>
            </div>
        </a>
        """

    html += """
    </div>

    <script>
        function filterProducts() {
            let input = document.getElementById('searchInput').value.toLowerCase();
            let cards = document.getElementsByClassName('card');

            for (let i = 0; i < cards.length; i++) {
                let code = cards[i].getAttribute('data-code');
                let title = cards[i].getAttribute('data-title');
                
                if (code === input || code.includes(input) || title.includes(input)) {
                    cards[i].style.display = "";
                } else {
                    cards[i].style.display = "none";
                }
            }
        }
    </script>

    </body>
    </html>
    """

    # Ensure repo directory exists (just in case)
    repo = Path(repo_path)
    repo.mkdir(parents=True, exist_ok=True)
    
    # Save the file
    index_path = repo / "shop.html"
    index_path.write_text(html, encoding="utf-8")
    
    print(f"Successfully generated HTML store at: {index_path}")
    print(f"Total products on page: {len(products)}")

if __name__ == "__main__":
    # Test by generating into the static folder so it can be viewed at http://localhost:8000/static/index.html
    TEST_FOLDER = "C:/Users/maike/.gemini/antigravity/scratch/aliexpress-automation/static"
    generate_shop_html(TEST_FOLDER)
