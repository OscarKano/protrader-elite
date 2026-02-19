class AvitoTrendsTracker {
    constructor() {
        this.storageKey = 'avito_trends_listings';
        this.listings = JSON.parse(localStorage.getItem(this.storageKey)) || this.getSeedData();
        this.form = document.getElementById('listingForm');
        this.categoryStatsNode = document.getElementById('categoryStats');
        this.topListingsNode = document.getElementById('topListings');
        this.clearBtn = document.getElementById('clearBtn');
        this.init();
    }

    init() {
        this.persist();
        this.render();
        this.form.addEventListener('submit', (event) => this.addListing(event));
        this.clearBtn.addEventListener('click', () => this.clearAll());
    }

    addListing(event) {
        event.preventDefault();

        const listing = {
            id: Date.now(),
            title: document.getElementById('title').value.trim(),
            category: document.getElementById('category').value.trim(),
            price: Number(document.getElementById('price').value),
            views: Number(document.getElementById('views').value),
            favorites: Number(document.getElementById('favorites').value),
            contacts: Number(document.getElementById('contacts').value),
            sold: document.getElementById('sold').checked,
            createdAt: new Date().toISOString()
        };

        this.listings.unshift(listing);
        this.persist();
        this.render();
        this.form.reset();
    }

    clearAll() {
        this.listings = [];
        this.persist();
        this.render();
    }

    buildCategoryStats() {
        const stats = {};

        this.listings.forEach((item) => {
            if (!stats[item.category]) {
                stats[item.category] = {
                    category: item.category,
                    total: 0,
                    sold: 0,
                    views: 0,
                    contacts: 0
                };
            }

            stats[item.category].total += 1;
            stats[item.category].sold += item.sold ? 1 : 0;
            stats[item.category].views += item.views;
            stats[item.category].contacts += item.contacts;
        });

        return Object.values(stats)
            .map((item) => ({
                ...item,
                conversion: item.views ? Math.round((item.contacts / item.views) * 100) : 0,
                salesRate: item.total ? Math.round((item.sold / item.total) * 100) : 0,
                trendScore: item.views + (item.contacts * 8) + (item.sold * 150)
            }))
            .sort((a, b) => b.trendScore - a.trendScore);
    }

    renderCategoryStats() {
        const categories = this.buildCategoryStats();

        if (!categories.length) {
            this.categoryStatsNode.innerHTML = '<p class="empty-state">Пока нет данных. Добавьте первое объявление.</p>';
            return;
        }

        this.categoryStatsNode.innerHTML = categories.map((item, index) => `
            <article class="trend-item">
                <div>
                    <p class="trend-rank">#${index + 1} ${item.category}</p>
                    <p class="trend-meta">Объявлений: ${item.total} • Продано: ${item.sold} (${item.salesRate}%)</p>
                    <p class="trend-meta">Просмотры: ${item.views} • Конверсия в обращения: ${item.conversion}%</p>
                </div>
                <strong class="trend-score">Score ${item.trendScore}</strong>
            </article>
        `).join('');
    }

    renderTopListings() {
        const top = [...this.listings]
            .sort((a, b) => b.views - a.views)
            .slice(0, 8);

        if (!top.length) {
            this.topListingsNode.innerHTML = '<p class="empty-state">Нет данных для отображения.</p>';
            return;
        }

        this.topListingsNode.innerHTML = top.map((item, index) => `
            <article class="trend-item">
                <div>
                    <p class="trend-rank">#${index + 1} ${item.title}</p>
                    <p class="trend-meta">${item.category} • ${item.price.toLocaleString('ru-RU')} ₽</p>
                    <p class="trend-meta">Просмотры: ${item.views} • Избранное: ${item.favorites} • Обращения: ${item.contacts}</p>
                </div>
                <strong class="trend-score ${item.sold ? 'sold' : ''}">${item.sold ? 'Продано' : 'В продаже'}</strong>
            </article>
        `).join('');
    }

    render() {
        this.renderCategoryStats();
        this.renderTopListings();
    }

    persist() {
        localStorage.setItem(this.storageKey, JSON.stringify(this.listings));
    }

    getSeedData() {
        return [
            { id: 1, title: 'iPhone 13 128GB', category: 'Смартфоны', price: 44900, views: 620, favorites: 88, contacts: 36, sold: true },
            { id: 2, title: 'PlayStation 5 Digital', category: 'Игровые приставки', price: 38900, views: 540, favorites: 73, contacts: 31, sold: true },
            { id: 3, title: 'Коляска 3 в 1', category: 'Детские товары', price: 17000, views: 440, favorites: 45, contacts: 19, sold: false },
            { id: 4, title: 'Велосипед горный', category: 'Спорт и отдых', price: 23000, views: 355, favorites: 37, contacts: 14, sold: false },
            { id: 5, title: 'Dyson V11', category: 'Бытовая техника', price: 25900, views: 510, favorites: 67, contacts: 28, sold: true }
        ];
    }
}

document.addEventListener('DOMContentLoaded', () => {
    new AvitoTrendsTracker();
});
