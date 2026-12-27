/* Brands for the suggestions in the fit check. One line each: name | what it sells | word lists | 18+ kind | other names.
   Word lists are what viewers say about such products; the creator can change them. Add a brand by adding a line. */
'use strict';
window.BRANDS = (() => {
  const words = {
    spice: 'masala, spices, recipe, cooking, curry, मसाला, रेसिपी', staple: 'atta, rice, dal, recipe, cooking, roti, आटा, दाल', oil: 'cooking oil, ghee, recipe, frying, cooking, घी, तेल',
    dairy: 'milk, butter, cheese, paneer, ghee, curd, recipe, दूध, पनीर', snack: 'snack, namkeen, chips, bhujia, tea time, नमकीन', noodle: 'noodles, maggi, pasta, instant noodles, quick recipe',
    biscuit: 'biscuit, cookies, tea time, snack, baking, बिस्कुट', sweet: 'chocolate, dessert, cake, sweets, mithai, baking, मिठाई', tea: 'tea, chai, coffee, चाय, कॉफी', drink: 'juice, cold drink, soda, summer drink, energy drink, sherbet',
    ready: 'ready to eat, frozen food, quick recipe, instant, breakfast, snack', meat: 'chicken, mutton, fish, eggs, biryani, recipe, चिकन', health: 'healthy, protein, oats, breakfast, nutrition, honey',
    fastfood: 'burger, pizza, fast food, fried chicken, food review, street food', delivery: 'food delivery, order online, restaurant, food review, groceries', cookware: 'kitchen, cookware, pressure cooker, tawa, kadhai, pan, recipe, cooking',
    appliance: 'mixer grinder, air fryer, kitchen, microwave, oven, appliance, recipe', home: 'washing machine, fridge, refrigerator, air conditioner, tv, home appliance', fan: 'fan, lights, led, water heater, home improvement',
    skin: 'skincare, face wash, sunscreen, serum, moisturiser, glowing skin, beauty', makeup: 'makeup, lipstick, foundation, kajal, beauty, makeup tutorial, मेकअप', hair: 'hair care, shampoo, hair oil, hair fall, hair growth, बाल',
    groom: 'beard, shaving, grooming, trimmer, perfume, hair wax', soap: 'soap, body wash, skincare, bath, साबुन', oral: 'toothpaste, teeth, dental, toothbrush', clean: 'cleaning, laundry, detergent, home cleaning, kitchen cleaning, सफाई',
    baby: 'baby, newborn, diaper, baby care, parenting, toddler, mom', period: 'periods, sanitary pads, menstrual, women health', ayur: 'ayurveda, herbal, immunity, home remedy, chyawanprash, आयुर्वेद',
    medicine: 'medicine, health, pharmacy, doctor, health check', gym: 'whey protein, gym, workout, fitness, supplements', cloth: 'fashion, outfit, haul, dress, shirt, jeans, styling', ethnic: 'saree, kurti, lehenga, ethnic wear, wedding outfit, साड़ी',
    jewel: 'jewellery, jewelry, gold, diamond, necklace, wedding, गहने', shoe: 'shoes, sneakers, footwear, sandals, running shoes', sport: 'sports, running, workout, cricket, football, gym', watch: 'watch, watches, smartwatch, unboxing',
    eyewear: 'glasses, sunglasses, spectacles, eyewear', bag: 'bag, backpack, luggage, suitcase, travel packing', shop: 'haul, online shopping, sale, unboxing, shopping', phone: 'smartphone, phone, unboxing, camera test, tech review, mobile',
    laptop: 'laptop, computer, gaming laptop, tech review, unboxing', audio: 'earbuds, headphones, speaker, unboxing, tech review', camera: 'camera, vlogging, lens, photography, video shoot', telecom: 'recharge, 5g, internet, broadband, mobile data',
    stream: 'web series, movie, binge watch, trailer, show', music: 'music, song, playlist, podcast', bank: 'bank, savings account, credit card, loan, finance, budget', pay: 'upi, payment, cashback, online payment, credit card',
    invest: 'stock market, mutual fund, investing, trading, sip, finance, शेयर बाजार', insure: 'insurance, term plan, health insurance, claim, finance', learn: 'exam, study, course, class, coaching, jee, neet, upsc, पढ़ाई', skill: 'online course, coding, career, skills, job',
    car: 'car, suv, test drive, car review, road trip, mileage', bike: 'bike, motorcycle, scooter, ride, mileage, bike review', ev: 'electric scooter, electric vehicle, ev, charging, mileage', tyre: 'tyre, tyres, car, bike, road trip',
    travel: 'travel, trip, hotel, flight, itinerary, vacation, यात्रा', cab: 'cab, taxi, commute, ride', decor: 'home decor, furniture, sofa, interior, room makeover, mattress', paint: 'paint, wall, home makeover, interior, waterproofing',
    build: 'cement, house construction, home building, plywood, tiles', pet: 'dog, cat, pet, puppy, pet food', toy: 'toys, kids, children, unboxing, playing', beer: 'beer, party, cocktail', spirit: 'whisky, cocktail, party, bar'
  };
  const list = `
Aashirvaad|atta, multigrain flour, salt and organic staples|staple||ITC
Tata Sampann|spices, dals, poha and other packaged staples|spice staple||Tata Consumer
Tata Salt|iodised and low-sodium salt|staple
Everest|ground and blended spices|spice||Everest Masala
MDH|ground and blended spices|spice||Mahashian Di Hatti
Catch|spices, salt and spring water|spice
Badshah Masala|ground and blended spices|spice
Eastern|spices, masala blends and breakfast mixes|spice
MTR Foods|breakfast mixes, ready-to-eat meals, spices and pickles|ready spice
Gits|instant mixes and ready meals|ready
Mother's Recipe|pickles, pastes, papads and ready mixes|ready spice
Suhana|spices, ready mixes and pickles|spice ready
India Gate|basmati rice|staple||KRBL
Daawat|basmati and other rice|staple||LT Foods
Fortune|edible oils, atta, rice, besan and pulses|oil staple||Adani Wilmar
Saffola|cooking oils, oats, honey and soya|oil health||Marico
Dhara|edible oils|oil
Sundrop|edible oils and peanut butter|oil
Gemini|edible oils|oil
Amul|milk, butter, cheese, paneer, ghee, ice cream and chocolate|dairy
Mother Dairy|milk, curd, paneer, ice cream, frozen vegetables and oils|dairy
Nandini|milk, curd, ghee and milk sweets|dairy||KMF
Britannia|biscuits, bread, cakes, rusk and cheese|biscuit dairy
Parle|biscuits, sweets and snacks|biscuit snack||Parle-G Parle Products
Sunfeast|biscuits, cookies, noodles and milkshakes|biscuit noodle||ITC Yippee
Unibic|cookies and biscuits|biscuit
Haldiram's|namkeen, sweets, frozen snacks and restaurants|snack sweet||Haldiram
Bikaji|bhujia, namkeen, papad and sweets|snack sweet
Balaji Wafers|potato wafers and namkeen|snack
Lay's|potato chips|snack||Lays PepsiCo
Kurkure|corn and rice puff snacks|snack||PepsiCo
Bingo|chips and finger snacks|snack||ITC
Too Yumm|baked and multigrain snacks|snack
Maggi|instant noodles, sauces, soups and seasonings|noodle||Nestle Nestlé
Ching's Secret|Desi Chinese noodles, sauces, soups and masalas|noodle spice||Chings
Knorr|soups, noodles and seasonings|noodle ready
Kissan|jam, ketchup and squashes|ready
Nestlé|noodles, coffee, chocolate, milk products and baby food|noodle tea sweet||Nestle Nescafe KitKat Maggi
Cadbury|chocolates, chocolate drinks and biscuits|sweet||Mondelez Dairy Milk Bournvita Oreo
Ferrero Rocher|chocolates|sweet||Ferrero Kinder Nutella
Hershey's|chocolates, syrups and spreads|sweet||Hersheys
Weikfield|custard powder, baking powder, pasta and mushrooms|sweet noodle
Bournvita|chocolate health drink for children|health||Cadbury
Horlicks|malted health drinks|health||Hindustan Unilever
Complan|nutrition drinks for children|health
Quaker|oats and muesli|health
Kellogg's|breakfast cereals, muesli and oats|health||Kelloggs
Yoga Bar|protein bars, muesli and oats|health gym
The Whole Truth|protein bars, protein powder, dark chocolate and muesli|health gym
Dabur|honey, chyawanprash, hair oil, juices and toothpaste|ayur hair health||Dabur Honey Real Vatika
Patanjali|ayurvedic products, ghee, atta, toothpaste and personal care|ayur staple
Himalaya|herbal face wash, baby care and wellness products|ayur skin baby||Himalaya Wellness
Baidyanath|ayurvedic medicines and health tonics|ayur
Zandu|balms, ayurvedic products and honey|ayur||Emami
Hamdard|unani medicines, Rooh Afza and honey|ayur drink||Rooh Afza
Tata Tea|packaged tea|tea||Tata Consumer
Red Label|packaged tea|tea||Brooke Bond Hindustan Unilever
Wagh Bakri|packaged tea|tea
Society Tea|packaged tea|tea
Nescafé|instant coffee and ready-to-drink coffee|tea||Nescafe Nestle
Bru|instant and filter coffee|tea||Hindustan Unilever
Sleepy Owl|cold brew, instant and ground coffee|tea
Blue Tokai|roasted coffee, brewing equipment and cafes|tea
Starbucks|coffee, drinks and cafe food|tea
Coca-Cola|soft drinks, juices and water|drink||Coke Thums Up Sprite Limca Maaza
Pepsi|soft drinks|drink||PepsiCo
Red Bull|energy drinks|drink
Sting|energy drinks|drink||PepsiCo
Frooti|mango drinks|drink||Parle Agro Appy
Paper Boat|traditional Indian drinks, juices, chikki and snacks|drink snack
Real|packaged fruit juices|drink||Dabur Real
Bisleri|packaged drinking water and soft drinks|drink
Rasna|instant drink mixes|drink
Licious|fresh meat, chicken, seafood and ready-to-cook food|meat
FreshToHome|fresh fish, chicken and meat|meat
Venky's|chicken, eggs and ready-to-cook chicken|meat||Venkys
McCain|frozen fries and potato snacks|ready
ID Fresh Food|idli dosa batter, parotas, paneer and filter coffee|ready||iD Fresh
McDonald's|burgers, fries and fast food|fastfood||McDonalds
KFC|fried chicken and burgers|fastfood
Domino's|pizza and sides|fastfood||Dominos
Pizza Hut|pizza and sides|fastfood
Burger King|burgers and fast food|fastfood
Subway|sandwiches and wraps|fastfood
Swiggy|food delivery, groceries through Instamart and dining out|delivery||Instamart
Zomato|food delivery and dining out|delivery||Eternal
Blinkit|quick delivery of groceries and daily needs|delivery||Grofers
Zepto|quick delivery of groceries and daily needs|delivery
BigBasket|online groceries|delivery||Big Basket
Talabat|food and grocery delivery in the Gulf|delivery
Noon|online shopping and grocery delivery in the Gulf|shop delivery
Careem|rides, food and grocery delivery and payments in the Gulf|cab delivery
Al Ain|water, milk, juices and poultry in the UAE|drink dairy||Al Ain Farms Al Ain Water
Almarai|milk, yoghurt, juices, bakery and poultry in the Gulf|dairy drink
Lulu|supermarkets and hypermarkets|shop delivery||LuLu Hypermarket
Prestige|pressure cookers, cookware and kitchen appliances|cookware appliance||TTK Prestige
Hawkins|pressure cookers and cookware|cookware
Pigeon|cookware, cooktops and kitchen appliances|cookware appliance||Stovekraft
Wonderchef|cookware, kitchen appliances and tools|cookware appliance
Borosil|glassware, storage and kitchen appliances|cookware appliance
Milton|bottles, casseroles, tiffins and storage|cookware
Cello|bottles, kitchenware, storage and stationery|cookware
Tupperware|food storage containers and bottles|cookware
Bajaj Electricals|mixers, fans, irons, water heaters and lights|appliance fan||Bajaj
Philips|air fryers, mixers, grooming products and lighting|appliance groom
Preethi|mixer grinders and kitchen appliances|appliance
Butterfly|mixer grinders, gas stoves and cookers|appliance cookware
Kent|water purifiers and kitchen appliances|appliance||Kent RO
Eureka Forbes|water purifiers and vacuum cleaners|appliance clean||Aquaguard
LG|TVs, fridges, washing machines and air conditioners|home
Samsung|smartphones, TVs, fridges and washing machines|phone home||Galaxy
Whirlpool|fridges, washing machines and air conditioners|home
Haier|fridges, washing machines, TVs and air conditioners|home
IFB|washing machines, microwaves and dishwashers|home appliance
Godrej|fridges, locks, furniture, soaps and hair colour|home soap decor||Godrej Cinthol
Voltas|air conditioners and coolers|home
Havells|fans, lights, switches, water heaters and appliances|fan appliance
Crompton|fans, lights, pumps and kitchen appliances|fan appliance
Orient Electric|fans, lights, coolers and switches|fan
Atomberg|energy-saving fans, mixer grinders and smart locks|fan appliance
Hindustan Unilever|soaps, detergents, skincare, shampoo, tea and food|soap clean skin hair||HUL Unilever
Procter & Gamble|detergents, shampoo, diapers, razors and sanitary pads|clean hair baby||P&G
Lux|bath soaps and body wash|soap
Dove|soaps, body wash, shampoo and skincare|soap hair skin
Lifebuoy|germ-protection soaps and hand wash|soap
Dettol|antiseptic liquid, soaps, hand wash and cleaners|soap clean||Reckitt
Santoor|soaps, body lotion and hand wash|soap||Wipro
Mysore Sandal|sandalwood soaps and incense|soap
Fiama|shower gels and gel bars|soap||ITC
Pond's|face creams, talc and face wash|skin||Ponds
Nivea|body lotion, face care, deodorants and lip care|skin
Garnier|face wash, serums, hair colour and shampoo|skin hair
L'Oréal|hair colour, shampoo, skincare and makeup|hair makeup skin||Loreal L'Oreal Paris
Neutrogena|sunscreen, face wash and moisturisers|skin
Cetaphil|cleansers and moisturisers for sensitive skin|skin
Lakmé|makeup, skincare and salons|makeup skin||Lakme
Maybelline|makeup such as mascara, foundation and lipstick|makeup
Sugar Cosmetics|lipsticks, foundation and other makeup|makeup
Nykaa|online beauty store, makeup, skincare and fashion|makeup skin shop
Colorbar|makeup and skincare|makeup
Swiss Beauty|makeup products|makeup
MyGlamm|makeup and skincare|makeup skin
Huda Beauty|makeup and skincare from Dubai|makeup
Mamaearth|toxin-free skincare, hair care and baby care|skin hair baby||Honasa
The Derma Co|serums, sunscreen and active skincare|skin
Minimalist|serums, sunscreen and active skincare|skin
Plum|vegan skincare, hair care and makeup|skin hair
WOW Skin Science|shampoo, hair oil and skincare|hair skin
Forest Essentials|luxury ayurvedic skincare and hair care|skin ayur
Biotique|ayurvedic skincare and hair care|skin ayur
Kama Ayurveda|ayurvedic skincare and hair oils|skin hair ayur
Parachute|coconut oil and hair oils|hair||Marico
Indulekha|ayurvedic hair oil and shampoo|hair ayur
Head & Shoulders|anti-dandruff shampoo|hair
Pantene|shampoo and conditioner|hair
Sunsilk|shampoo and conditioner|hair
Gillette|razors, blades and shaving products|groom
Beardo|beard oil, grooming, perfumes and trimmers for men|groom
Bombay Shaving Company|razors, shaving, trimmers and hair removal|groom
The Man Company|grooming, beard care and perfumes for men|groom
Ustraa|beard, hair and skin products for men|groom
Fogg|deodorants and perfumes|groom
Colgate|toothpaste, toothbrushes and mouthwash|oral
Sensodyne|toothpaste for sensitive teeth|oral
Surf Excel|detergent powder, liquid and bars|clean
Ariel|detergent powder, liquid and pods|clean
Tide|detergent powder and bars|clean
Vim|dishwash bars and liquid|clean
Harpic|toilet and bathroom cleaners|clean
Lizol|floor and surface cleaners|clean
Pampers|diapers and baby wipes|baby
Huggies|diapers and baby wipes|baby
Johnson's Baby|baby soap, shampoo, oil and lotion|baby||Johnson and Johnson
FirstCry|baby clothes, toys, diapers and baby gear|baby toy
The Moms Co|skincare for mothers and babies|baby skin
Whisper|sanitary pads|period
Stayfree|sanitary pads|period
Tata 1mg|online medicines, lab tests and doctor advice|medicine||1mg
PharmEasy|online medicines and lab tests|medicine
Apollo Pharmacy|medicines, health products and pharmacies|medicine||Apollo 24 7
Netmeds|online medicines and health products|medicine
MuscleBlaze|whey protein, gainers and supplements|gym
Optimum Nutrition|whey protein and sports supplements|gym
Cult.fit|gyms, workout classes, sportswear and fitness equipment|gym sport||Cultfit Curefit
Myntra|online fashion, footwear and beauty|cloth shop
Ajio|online fashion and footwear|cloth shop||Reliance
Meesho|low-cost online shopping for fashion and home|shop cloth
Amazon|online shopping, streaming and devices|shop||Amazon India Prime
Flipkart|online shopping for phones, fashion and home|shop
Zara|clothes, shoes and accessories|cloth
H&M|clothes and accessories|cloth
Westside|clothes, footwear and home products|cloth||Trent
Zudio|low-price clothes, footwear and beauty|cloth||Trent
Max Fashion|clothes and footwear for the family|cloth
Levi's|jeans, shirts and jackets|cloth||Levis
Allen Solly|office and casual clothes|cloth
Raymond|suits, fabrics and menswear|cloth
Snitch|fashion clothes for men|cloth
Bewakoof|printed T-shirts and casual clothes|cloth
Fabindia|handmade ethnic clothes, furniture and organic food|ethnic decor
Biba|kurtas and ethnic wear for women|ethnic
W for Woman|kurtas and fusion wear for women|ethnic
Manyavar|wedding and festive ethnic wear for men|ethnic||Mohey Vedant
Libas|kurtas and ethnic wear for women|ethnic
Tanishq|gold and diamond jewellery|jewel||Titan
Kalyan Jewellers|gold and diamond jewellery|jewel
Malabar Gold & Diamonds|gold and diamond jewellery|jewel||Malabar Gold
Joyalukkas|gold and diamond jewellery|jewel
CaratLane|everyday gold and diamond jewellery|jewel
GIVA|silver and gold jewellery|jewel
Titan|watches, smartwatches, jewellery and eyewear|watch jewel
Fastrack|watches, bags and sunglasses for young people|watch bag||Titan
Casio|watches, calculators and keyboards|watch
Bata|shoes, sandals and school shoes|shoe
Nike|sports shoes, clothes and gear|shoe sport
Adidas|sports shoes, clothes and gear|shoe sport
Puma|sports shoes, clothes and gear|shoe sport
Skechers|walking and sports shoes|shoe
Campus|sports shoes and sandals|shoe||Campus Shoes
Crocs|clogs and sandals|shoe
Decathlon|sports equipment, clothes and shoes|sport shoe
Lenskart|glasses, sunglasses and contact lenses|eyewear
Ray-Ban|sunglasses and glasses|eyewear
American Tourister|suitcases, backpacks and travel bags|bag
Safari|suitcases and backpacks|bag
Wildcraft|backpacks, trekking gear and outdoor clothes|bag
Mokobara|suitcases and travel bags|bag
Apple|iPhone, Mac, iPad, watches and earphones|phone laptop audio||iPhone
Xiaomi|smartphones, TVs and smart devices|phone home||Redmi Mi
OnePlus|smartphones, earbuds and tablets|phone audio
Vivo|smartphones|phone
Oppo|smartphones and earbuds|phone
Realme|smartphones, earbuds and tablets|phone
Motorola|smartphones|phone||Moto
Nothing|smartphones and earbuds|phone audio
Google|Pixel phones, software and online services|phone||Pixel
HP|laptops, desktops and printers|laptop
Dell|laptops, desktops and monitors|laptop||Alienware
Lenovo|laptops, tablets and desktops|laptop
Asus|laptops, gaming devices and phones|laptop||ROG
Acer|laptops, monitors and desktops|laptop
boAt|earbuds, headphones, speakers and smartwatches|audio watch
Noise|smartwatches and earbuds|watch audio
JBL|speakers, headphones and earbuds|audio||Harman
Sony|TVs, headphones, cameras and PlayStation|audio camera home||PlayStation
Canon|cameras, lenses and printers|camera
Nikon|cameras and lenses|camera
GoPro|action cameras|camera
DJI|drones, action cameras and gimbals|camera
Insta360|360-degree and action cameras|camera
Jio|mobile network, broadband and digital services|telecom||Reliance Jio
Airtel|mobile network, broadband and DTH|telecom
Vi|mobile network|telecom||Vodafone Idea
Netflix|streaming of films and series|stream
JioHotstar|streaming of films, series and sport|stream||Hotstar Disney
Zee5|streaming of films and series|stream
Sony LIV|streaming of films, series and sport|stream||SonyLIV
Spotify|music and podcast streaming|music
HDFC Bank|bank accounts, credit cards and loans|bank
ICICI Bank|bank accounts, credit cards and loans|bank
State Bank of India|bank accounts, loans and cards|bank||SBI
Axis Bank|bank accounts, credit cards and loans|bank
Kotak Mahindra Bank|bank accounts, cards, loans and investments|bank||Kotak 811
Emirates NBD|bank accounts, cards and loans in the UAE|bank
Bajaj Finserv|loans, EMI cards and insurance|bank insure
PhonePe|UPI payments, recharges and insurance|pay
Google Pay|UPI and online payments|pay||GPay
Paytm|UPI payments, recharges and ticket booking|pay
CRED|credit card bill payments and rewards|pay
Zerodha|stock trading and mutual fund platform|invest||Kite
Groww|stock and mutual fund investing app|invest
Upstox|stock trading and investing app|invest
Angel One|stock broking and investing app|invest
ICICI Securities|stock broking, mutual funds and wealth services|invest||ICICI Direct
LIC|life insurance|insure||Life Insurance Corporation
Policybazaar|online comparison and sale of insurance|insure
ACKO|car, bike and health insurance|insure
HDFC Life|life insurance and savings plans|insure
Star Health|health insurance|insure
Physics Wallah|JEE, NEET and other exam courses|learn||PW
Unacademy|online exam courses|learn
Vedantu|online school and exam tuition|learn
Allen|JEE and NEET coaching|learn
upGrad|online degrees and career courses|skill
Coursera|online courses and certificates|skill
Udemy|online courses|skill
Scaler|tech and data courses for working people|skill
Maruti Suzuki|cars and car service|car
Hyundai|cars and SUVs|car
Tata Motors|cars, electric cars and commercial vehicles|car ev
Mahindra|SUVs, electric cars and tractors|car ev
Toyota|cars and SUVs|car
Kia|cars and SUVs|car
Honda|cars, motorcycles and scooters|car bike
MG Motor|SUVs and electric cars|car ev||JSW MG
Hero MotoCorp|motorcycles and scooters|bike||Hero
Bajaj Auto|motorcycles, scooters and three-wheelers|bike||Bajaj Pulsar Chetak
TVS|motorcycles, scooters and electric scooters|bike ev
Royal Enfield|motorcycles, riding gear and clothes|bike
Yamaha|motorcycles, scooters and musical instruments|bike
KTM|sports motorcycles|bike
Ather|electric scooters|ev
Ola Electric|electric scooters|ev
MRF|tyres|tyre
CEAT|tyres|tyre
Apollo Tyres|tyres|tyre
MakeMyTrip|flight, hotel and holiday booking|travel||MMT
Goibibo|flight and hotel booking|travel
Booking.com|hotel and stay booking|travel
Airbnb|homestays and experiences|travel
OYO|budget hotels|travel
IndiGo|flights|travel
Air India|flights|travel
Emirates|flights and holidays|travel
Etihad|flights and holidays|travel
Uber|cab, auto and bike rides|cab
Ola|cab, auto and bike rides|cab||Ola Cabs
Rapido|bike taxi, auto and cab rides|cab
IKEA|furniture, home decor and kitchenware|decor
Pepperfry|furniture and home decor|decor
Home Centre|furniture, home decor and kitchenware|decor
Wakefit|mattresses, furniture and home products|decor
Sleepwell|mattresses and pillows|decor
The Sleep Company|mattresses, chairs and pillows|decor
Asian Paints|paints, waterproofing and home decor|paint
Berger|paints and waterproofing|paint||Berger Paints
Nerolac|paints|paint||Kansai Nerolac
Dulux|paints|paint
Fevicol|adhesives|build||Pidilite
UltraTech|cement and building products|build
Kajaria|tiles and bathware|build
Greenply|plywood|build
Pedigree|dog food|pet
Whiskas|cat food|pet
Royal Canin|dog and cat food|pet
Drools|dog and cat food|pet
LEGO|building toys|toy
Hot Wheels|toy cars and tracks|toy||Mattel
Barbie|dolls and toys|toy||Mattel
Funskool|toys and board games|toy
Kingfisher|beer and packaged water|beer|alcohol|United Breweries
Budweiser|beer|beer|alcohol
Bira 91|beer|beer|alcohol|Bira
Heineken|beer|beer|alcohol
Johnnie Walker|whisky|spirit|alcohol|Diageo
Royal Stag|whisky|spirit|alcohol
Bacardi|rum and ready-to-drink cocktails|spirit|alcohol
Old Monk|rum|spirit|alcohol`.trim().split('\n').map(l => { const [name, sells, lists, adults = '', also = ''] = l.split('|'); return { name, sells, lists: lists.split(' '), adults, also }; });
  const plain = s => s.normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase().replace(/&/g, ' and ').replace(/['’.]/g, '').replace(/[^\p{L}\p{N}\p{M}]+/gu, ' ').trim();
  for (const b of list) { b.key = plain(b.name); b.rest = plain(b.also); b.goods = plain(b.sells); }
  /** Brands that Ping added after a creator asked. They replace a built-in one with the same name. */
  function add(more) {
    for (const m of more) {
      const b = { name: m.name, sells: m.sells, words: m.topics, adults: m.adults || '', key: plain(m.name), rest: '', goods: plain(m.sells) }, i = list.findIndex(x => x.key === b.key);
      if (i < 0) list.push(b); else list[i] = b;
    }
  }
  const has = name => list.some(b => b.key === plain(name));
  /** Name first, then other names, then what it sells, so "spices" finds spice brands too. */
  function find(text, most = 7) {
    const q = plain(text);
    if (q.length < 2) return [];
    const at = s => (' ' + s).includes(' ' + q);
    const rank = b => b.key === q ? 0 : b.key.startsWith(q) ? 1 : at(b.key) ? 2 : at(b.rest) ? 3 : q.length > 2 && at(b.goods) ? 4 : 9;
    return list.map(b => [rank(b), b]).filter(x => x[0] < 9).sort((a, b) => a[0] - b[0]).slice(0, most).map(x => x[1]);
  }
  /** The search words for a brand, mixed evenly from its lists: at most 14, so one brand never matches everything. */
  function topics(lists) {
    const all = lists.map(k => words[k].split(', ')), out = [];
    for (let i = 0; i < 12; i++) for (const a of all) if (a[i] && !out.includes(a[i])) out.push(a[i]);
    return out.slice(0, 14).join(', ');
  }
  return { list, words, find, topics, add, has };
})();
