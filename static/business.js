// Keep imported business descriptions intact, but group them by counter service.
const businessGroups = [
  ["取现", /取现|提现|取款|支取|提取现金/],
  ["汇款", /汇款|汇出|电汇/],
  ["转账", /转账|转帐|转款|划转/],
  ["开户", /开户|开立账户|开卡/],
  ["电子银行", /电子银行|手机银行|网银|网上银行/],
  ["存款", /存款|存现/],
  ["贷款", /贷款|信贷/],
  ["银行卡", /银行卡|信用卡|借记卡|补卡|挂失/],
  ["其他", /.*/]
];
function categoryOf(text) {
  return businessGroups.find(([,pattern]) => pattern.test(text))[0];
}
