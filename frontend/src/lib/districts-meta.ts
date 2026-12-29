export interface DistrictSeoMeta {
  code: string;
  label: string;
  nameZh: string;
  nameEn: string;
  descriptionZh: string;
}

export const SITE_BASE_URL =
  process.env.NEXT_PUBLIC_SITE_URL || "https://76hse.duckdns.org";

export const DISTRICTS_META: DistrictSeoMeta[] = [
  {
    code: "west_kowloon",
    label: "四小龍",
    nameZh: "四小龍",
    nameEn: "West Kowloon Four Little Dragons",
    descriptionZh:
      "追蹤荔枝角四小龍（昇悅居、宇晴軒、泓景臺、碧海藍天）、星匯居及幸俊苑每日成交實呎、現時放盤減價及車位行情。",
  },
  {
    code: "cheung_sha_wan",
    label: "長沙灣",
    nameZh: "長沙灣",
    nameEn: "Cheung Sha Wan",
    descriptionZh:
      "追蹤長沙灣指標屋苑（喜雅、喜薈、喜漾、睿峰、映築、一號．西九龍、麗翠苑）每日實質成交、放盤叫價及銀行估價。",
  },
  {
    code: "nam_cheong",
    label: "南昌",
    nameZh: "南昌",
    nameEn: "Nam Cheong",
    descriptionZh:
      "追蹤南昌站指標屋苑（匯璽、維港匯、愛海頌、南昌一號、凱樂苑、凱德苑）每日成交實呎、現時放盤及居二/自由市場動態。",
  },
  {
    code: "olympic",
    label: "奧運",
    nameZh: "奧運",
    nameEn: "Olympic",
    descriptionZh:
      "追蹤奧運站指標屋苑（維港灣、柏景灣、帝柏海灣、浪澄灣、君匯港、一號銀海、富榮花園）每日實質成交、現時放盤及居二/自由市場動態。",
  },
  {
    code: "hung_hom",
    label: "紅磡",
    nameZh: "紅磡",
    nameEn: "Hung Hom",
    descriptionZh:
      "追蹤紅磡及黃埔指標屋苑（黃埔花園、海逸豪園、半島豪庭、海濱南岸、都會軒、紅磡灣中心、維港．星岸）每日成交與放盤走勢。",
  },
  {
    code: "to_kwa_wan",
    label: "土瓜灣",
    nameZh: "土瓜灣",
    nameEn: "To Kwa Wan",
    descriptionZh:
      "追蹤土瓜灣 34 校網指標屋苑（翔龍灣、傲雲峰、農圃道18號、欣榮花園、啟岸、津匯、冠山苑）每日成交與放盤減價紀錄。",
  },
  {
    code: "tko",
    label: "將軍澳",
    nameZh: "將軍澳",
    nameEn: "Tseung Kwan O",
    descriptionZh:
      "追蹤將軍澳市中心、坑口、調景嶺及日出康城 11 個指標屋苑每日成交實呎、放盤叫價及減價盤動態。",
  },
  {
    code: "tsing_yi",
    label: "青衣",
    nameZh: "青衣",
    nameEn: "Tsing Yi",
    descriptionZh:
      "追蹤青衣 12 個私樓及居屋指標屋苑（盈翠半島、灝景灣、海欣花園、藍澄灣、宏福花園、青華苑等）每日成交與放盤走勢。",
  },
  {
    code: "tsuen_wan",
    label: "荃灣",
    nameZh: "荃灣",
    nameEn: "Tsuen Wan",
    descriptionZh:
      "追蹤荃灣及荃灣西 15 個指標屋苑（麗城花園、昇柏山、萬景峯、海之戀、全．城滙、柏傲灣、綠楊新邨等）每日成交與放盤行情。",
  },
  {
    code: "kowloon_bay",
    label: "九龍灣",
    nameZh: "九龍灣",
    nameEn: "Kowloon Bay",
    descriptionZh:
      "追蹤九龍灣指標屋苑（德福花園、淘大花園、得寶花園、麗晶花園）每日實質成交、放盤叫價與 CCL 走勢對比。",
  },
  {
    code: "sha_tin",
    label: "沙田",
    nameZh: "沙田",
    nameEn: "Sha Tin",
    descriptionZh:
      "追蹤沙田 91 校網指標屋苑（沙田第一城、河畔花園、希爾頓中心、偉華中心、愉翠苑）每日成交實呎與放盤減價動態。",
  },
  {
    code: "taikoo",
    label: "太古／鰂魚涌",
    nameZh: "太古／鰂魚涌",
    nameEn: "Taikoo / Quarry Bay",
    descriptionZh:
      "追蹤港島東 14 校網指標屋苑（太古城、康怡花園、南豐新邨、康山花園）每日成交實呎、現時放盤與車位參考行情。",
  },
];

export const DISTRICT_SEO_BY_CODE: Record<string, DistrictSeoMeta> =
  Object.fromEntries(DISTRICTS_META.map((d) => [d.code, d]));
