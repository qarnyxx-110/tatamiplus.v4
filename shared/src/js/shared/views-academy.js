// Published course pages are served by Django in production Preview.
// The local shell deliberately has no fabricated course data.
function tpCourseList(){
 PT={t:'باشگاه مجازی',d:'دوره‌های آموزشی منتشرشدهٔ جودو'};
 return '<div class="w tp-empty-module"><p class="tp-eyebrow">باشگاه مجازی</p><h1>دوره‌های آموزشی</h1><div class="tp-state" role="status"><b>فعلاً دورهٔ منتشرشده‌ای برای نمایش وجود ندارد</b><p>با انتشار دوره در سامانه، سطح، مربی، مدت و جلسات قابل‌تماشا از همان اطلاعات واقعی نمایش داده می‌شود.</p></div><a class="btn" href="#/coaches">مشاهده مربیان</a></div>';
}
function tpCourseDetail(){return nfp('این دوره فعلاً در فهرست دوره‌های منتشرشده نیست','#/courses','مشاهده دوره‌ها')}
function tpEpisodeDetail(){return nfp('این جلسه در دوره‌های منتشرشده پیدا نشد','#/courses','مشاهده دوره‌ها')}
Object.assign(views,{
 academy:()=>coachesList(),
 courses:(n,raw)=>raw===undefined?tpCourseList():tpCourseDetail(raw),
 episode:()=>tpEpisodeDetail(),
});
