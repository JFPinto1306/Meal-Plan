from cookidoo_api import Cookidoo
from cookidoo_api.helpers import (
    get_country_options,
    get_language_options,
    get_localization_options,
)
from cookidoo_api.types import (
    CookidooAdditionalItem,
    CookidooConfig,
    CookidooIngredientItem,
)

import pandas as pd

import asyncio
from datetime import datetime
import os
import time
import webbrowser
import aiohttp
from dotenv import load_dotenv
from meal_plan import *

def convert_ingredients_to_grocery_list(ingredient_list,to_buy):
    prompt = f"""
    You are a top-tier search engine which is going to help me merge
    two lists of ingredients. For each ingredient in {ingredient_list}, you will check if it's present in {to_buy}.
    They come in different formats and the same ingredient may come in different names.
    Your task is to return the provided list with the ingredient names transformed
    to be equal to the one in the grocery list.
    For instance, if the ingredient is "1 clove of garlic" and the grocery list has "garlic", you should return "garlic".
    If an ingredient is not present in the grocery list, return it as is.
    One special attention point: if you see a quiche, you must add "massa folhada" to the list, as it's a common ingredient that is often forgotten.
    Return in json format with the following structure:
    final_ingredients_list:ingredient_list
    
    RETURN ONLY THE JSON, DO NOT RETURN ANY OTHER TEXT.
    """
    res = run_llm(prompt=prompt)
    output = json.loads(res.text.strip('```json'))
    return output['final_ingredients_list']

async def get_ingredients_from_food(food,to_buy,recipe,groceries,cookidoo):
    link = recipe[recipe['Refeição']==food]['Link'].values[0]
    if link.startswith('https://cookidoo.pt'):
        try:
            recipe_id = link.split('/')[-1]
            dets =  await cookidoo.get_recipe_details(recipe_id)
            for ingredient in dets.ingredients:
                
                # Stripping name and finding a match in grocery list
                name = ingredient.name.lower().strip()
                #groceries_list = [x.lower().strip() for x in list(set(groceries['Produto']))]
                #if name not in groceries_list:
                #    print(f"{name} not found in grocery list, searching with LLM.")
                #    name = find_ingredient_in_grocery_list(name,groceries_list).capitalize()
                
                # Getting quantity in g
                if 'g' in ingredient.description:
                    quantity = float(ingredient.description.split(' ')[0].strip())
                else:
                    print("Passed ingredient without g:",ingredient.name,ingredient.description)
                    quantity = 0
                    pass
                
                if name in to_buy:
                    to_buy[name]["Quantity"] += quantity
                    to_buy[name]["Meal"].append(food)
                else:
                    to_buy[name] = {"Quantity": quantity, "Meal": [food]}
        except:
            print("Error processing food:",food)
            to_buy[food] = {"Quantity": 1, "Meal": [food]}
    else:
        to_buy[food] = {"Quantity": 1, "Meal": [food]}
                
    return to_buy


async def main():
    load_dotenv()

    session = aiohttp.ClientSession()

    cookidoo = Cookidoo(
        session,
        cfg=CookidooConfig(
            email=os.environ["EMAIL"],
            password=os.environ["PASSWORD"],
        ),
    )
    # Login
    token = await cookidoo.login()
    sh = login_sheets()

    groceries = get_grocery_list(sh)
    recipe = get_recipees(sh)
    
    meals = get_meals_from_week(sh,3)
    to_buy = {}
    meals_det = list(set([v for d in meals.values() for v in d.values()]))
    for meal in meals_det:
        if meal not in recipe['Refeição'].values:
            print("Meal not in recipe list:",meal)
            continue
        try:
            to_buy = await get_ingredients_from_food(meal,to_buy,recipe,groceries,cookidoo)
        except:
            #wait for LLM to stop being a bitch
            time.sleep(30)
            to_buy = await get_ingredients_from_food(meal,to_buy,recipe,groceries,cookidoo)
        
    # sort to_buy by key
    to_buy = dict(sorted(to_buy.items()))
    df = pd.DataFrame.from_dict(to_buy,orient='index')
    df.index = convert_ingredients_to_grocery_list(df.index.tolist(),[x.lower().strip() for x in list(set(groceries['Produto']))])
    
    # Generate HTML with styling
    html_content = f"""
    <html>
    <head>
        <title>Grocery List</title>
        <style>
            body {{
                font-family: Arial, sans-serif;
                margin: 20px;
                background-color: #f5f5f5;
            }}
            h1 {{
                color: #333;
            }}
            table {{
                width: 100%;
                border-collapse: collapse;
                background-color: white;
                box-shadow: 0 2px 4px rgba(0,0,0,0.1);
            }}
            th {{
                background-color: #4CAF50;
                color: white;
                padding: 12px;
                text-align: left;
                border-bottom: 2px solid #ddd;
            }}
            td {{
                padding: 12px;
                border-bottom: 1px solid #ddd;
            }}
            tr:hover {{
                background-color: #f9f9f9;
            }}
        </style>
    </head>
    <body>
        <h1>Grocery List</h1>
        {df.to_html(header="true", table_id="table")}
    </body>
    </html>
    """
    
    return html_content
    
    
if __name__ == '__main__':
    html_result = asyncio.run(main())
    
    # Create output folder if it doesn't exist
    output_dir = os.path.join(os.path.dirname(__file__), 'output')
    os.makedirs(output_dir, exist_ok=True)
    
    # Save HTML file
    output_file = os.path.join(output_dir, 'grocery_list.html')
    with open(output_file, 'w', encoding='utf-8') as f:
        f.write(html_result)
    
    webbrowser.open(f'file://{os.path.abspath(output_file)}')
    print(f"Grocery list saved to: {output_file}")
