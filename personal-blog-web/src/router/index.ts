import { createRouter, createWebHistory } from 'vue-router'
import HomeView from '../views/HomeView.vue'
import PostDetailView from '../views/PostDetailView.vue'

// 导入管理员登录页面组件。
import AdminLoginView from '../views/AdminLoginView.vue'
// 导入新建草稿页面。
import AdminDraftView from '../views/AdminDraftView.vue'
// 导入按文章编号打开草稿的页面。
import AdminEditDraftView from '../views/AdminEditDraftView.vue'
// 导入后台文章列表页。
import AdminPostsView from '../views/AdminPostsView.vue'
const router = createRouter({
  history: createWebHistory(import.meta.env.BASE_URL),
  // 打开新页面从顶部阅读，浏览器后退时恢复列表位置。
  scrollBehavior(_to, _from, savedPosition) {
    return savedPosition ?? { top: 0 }
  },
  routes: [
    {
      path: '/',
      name: 'home',
      component: HomeView
    },
    {
      path: '/post/:id',
      name: 'post-detail',
      component: PostDetailView
    },
    // 打开 /admin/login 时显示管理员登录页。
    {
      path: '/admin/login',
      component: AdminLoginView
    },
    // 打开这个地址时，显示新建草稿表单。
    {
      path: '/admin/posts/new',
      component: AdminDraftView
    },
    // 访问 /admin/posts/:id/edit 时显示草稿编辑页。
    {
      path: '/admin/posts/:id/edit',
      component: AdminEditDraftView
    },
    // 打开 /admin/posts 时显示后台文章列表。
    {
      path: '/admin/posts',
      component: AdminPostsView
    }
  ]
})

export default router
