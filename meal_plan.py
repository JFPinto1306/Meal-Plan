import gspread
from google.oauth2.service_account import Credentials
import pandas as pd
import datetime
from dotenv import load_dotenv
import os
import json
import anthropic

def login_sheets():
    SCOPES = [
        "https://www.googleapis.com/auth/spreadsheets",
        "https://www.googleapis.com/auth/drive"
    ]

    creds = Credentials.from_service_account_file(
        "service_account.json",
        scopes=SCOPES
    )

    gc = gspread.authorize(creds)

    sh = gc.open_by_key("13aYJMDfM3LsIzx7EVnensL5Htu21yhNwz8cKYQX-JyM")
    
    return sh

def get_grocery_list(sh) -> pd.DataFrame:
    df = pd.DataFrame(sh.get_worksheet(0).get_all_values())
    df.columns = df.iloc[0]
    df = df.iloc[1:]
    return df

def get_recipees(sh) -> pd.DataFrame:
    df = pd.DataFrame(sh.get_worksheet(2).get_all_values())
    df.columns = df.iloc[0]
    df = df.iloc[1:]
    return df

def get_meals_from_week(sh,idx = 3):
    df = pd.DataFrame(sh.get_worksheet(idx).get_all_values())

    lunch_main = df.iloc[3][2:].tolist()
    lunch_side = df.iloc[4][2:].tolist()
    dinner = df.iloc[5][2:].tolist()
    out = pd.DataFrame(
        data = [lunch_main,lunch_side,dinner],
        columns =["Starting Sunday","Monday","Tuesday","Wednesday","Thursday","Friday","Saturday","Sunday"],
        index = ["Lunch (Main)","Lunch (Side)","Lunch (Dinner)"])
    return out.to_dict()

def make_new_week(sh):
    date = datetime.datetime.today().strftime('%d-%m-%Y')
    sheet_name = f"Meal Planning {date}"
    
    # Try to get the worksheet first
    try:
        return sh.worksheet(sheet_name)  # if exists, return immediately
    except gspread.WorksheetNotFound:
        pass  # sheet does not exist, continue to create it

    # Duplicate the source sheet
    source = sh.get_worksheet(3)
    new = source.duplicate(
        insert_sheet_index=3,    
        new_sheet_name=sheet_name
    )
    
    return new


def run_llm(prompt):

    load_dotenv()
    api_key = os.environ.get("APIKEY")

    client = anthropic.Anthropic(
    # defaults to os.environ.get("ANTHROPIC_API_KEY")
    api_key=api_key,
    )

    message = client.messages.create(
        model="claude-opus-4-7",
        max_tokens=20000,
        messages =[{"role": "user","content": [{"type": "text","text": prompt}]}],
        thinking={
            "type": "adaptive"
        }
    )
    res = [mes for mes in message.content if type(mes) == anthropic.types.text_block.TextBlock][0].text

    return res



def update_meal_plan(sh,res):
    
    try:
        output = json.loads(res.strip('```json').strip())
    except json.JSONDecodeError:
        print(f"Error decoding JSON: {res}")
        return

    meals = pd.DataFrame(output)
    if 'Lunch (Main)' in meals.columns:
        meals = meals.T
    
    new_sheet = make_new_week(sh)
    date = datetime.datetime.today().strftime('%d-%m-%Y')
    new_sheet.update(range_name = "C3",values = [[date]])    
    new_sheet.update(range_name = "C4:J6",values = meals.values.tolist())



def main():
    print("Fetching google sheets")
    sh = login_sheets()
    
    print("Fetching relevant sheets data")
    recipes = get_recipees(sh)
    most_recent_week = get_meals_from_week(sh,3)
    one_week_ago = get_meals_from_week(sh,4)
    two_weeks_ago = get_meals_from_week(sh,5)
    three_weeks_ago = get_meals_from_week(sh,6)
    four_weeks_ago = get_meals_from_week(sh,7)

    prompt = f"""
            You are a top-tier nutrionist helping me form a meal plan for 2 people. 

            You have access to the following list of recipes: {recipes}
            Additionally, you have access to the meals we had for the last 4 weeks: 
            Most recent week: {most_recent_week};
            Weeks before that: {one_week_ago},{two_weeks_ago},{three_weeks_ago},{four_weeks_ago}
            
            You will generate a json like to the ones provided with the meals I should have for this week.

            
            The final json format should be:
            Sunday: 
                Lunch (Main): x,
                Lunch (Side): y, 
                Dinner: z, 

            up until the next sunday, including.
            
            Keep in mind:
            - all lunches and dinners are assigned for at least 2 days.
            - Lunch on monday should be the same as lunch on sunday in the most recent week
            - We eat regular lunches and have only soup at dinner. 
            - Don't set a dinner for friday, as that is our date night.
            - Meals for the starting sunday lunch should be the same as the meals for the last sunday dinner in the most recent week (if it exists).
            - ABSOLUTELY do NOT repeat dishes from the most recent week.
            - Alternate meat and fish or vegetarian every 2 days
            - We prefer to repeat our favorites. Prioritize recipes with higher tiers: S and A
            - We go to the office tuesdays and wednesdays, so food on those days should be easy to pack
            - We want to consume a total of at least 160g of protein every day, coming mostly from lunch. 
            
            Return ONLY the json starting with ```json, never any added text (including paragraphs and \´n).
            Your output will be fed directly into a pd.DataFrame, so it needs to be properly formatted and parsable.
        """
    res = run_llm(prompt)
    
    print("Updating Sheets")    
    update_meal_plan(sh,res)
    
    print("Meal Plan Updated!")



if __name__ == "__main__":
    main()
