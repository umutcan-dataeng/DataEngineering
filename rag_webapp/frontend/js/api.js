const API_URL = "http://localhost:8001/sor";
const API_BASE = "http://localhost:8001";

// D3: API_BASE'e giden HER fetch isteğine otomatik credentials:'include' ekler
// (kullanici_token httpOnly cookie'sinin gönderilmesi için zorunlu). Admin
// endpoint'leri (Bearer header kullanıyor) ve dış çağrılar (ipapi.co) bundan
// etkilenmez - credentials:'include' zararsız, sadece cookie varsa gönderir.
const _orijinalFetch = window.fetch;
window.fetch = function (url, options = {}) {
  if (typeof url === "string" && url.startsWith(API_BASE)) {
    options = { ...options, credentials: "include" };
  }
  return _orijinalFetch(url, options);
};

async function adminFetch(url, options = {}) {
  // D3: Bearer token yerine cookie (credentials:'include' zaten global fetch
  // sarmalayıcısı tarafından ekleniyor). 401/403 durumunda artık admin
  // token temizlemiyoruz (o kavram kalktı) - sadece hatayı fırlatıyoruz,
  // çağıran taraf (domainsYamlYenile gibi) zaten yakalayıp mesaj gösteriyor.
  const response = await fetch(url, options);
  if (response.status === 401 || response.status === 403) {
    throw new Error("Yetkiniz yok ya da oturumunuz sona erdi.");
  }
  return response;
}