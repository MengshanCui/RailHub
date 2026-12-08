import React from 'react';
import { Box, Typography, Grid, LinearProgress } from '@mui/material';
import { Line, Doughnut, Bar, Pie } from 'react-chartjs-2'; // Import additional chart types
import {
  Chart as ChartJS,
  CategoryScale,
  LinearScale,
  PointElement,
  LineElement,
  ArcElement,
  BarElement,
  Title,
  Tooltip,
  Legend,
} from 'chart.js';
import { AttachMoney, People, Task, TrendingUp, ArrowUpward, ArrowDownward } from '@mui/icons-material'; // Import icons

ChartJS.register(
  CategoryScale,
  LinearScale,
  PointElement,
  LineElement,
  ArcElement,
  BarElement,
  Title,
  Tooltip,
  Legend
);

const StatisticsTab: React.FC = () => {
  // Example data
  const lineChartData = {
    labels: ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun'],
    datasets: [
      {
        label: 'Sales',
        data: [15000, 12000, 17000, 14000, 19000, 21000],
        borderColor: '#6366F1',
        backgroundColor: 'rgba(99, 102, 241, 0.08)',
        tension: 0.4,
      },
    ],
  };

  const lineChartOptions = {
    responsive: true,
    maintainAspectRatio: false, // Allow the chart to resize properly
    plugins: {
      legend: { display: false },
      title: { display: false },
    },
    scales: {
      y: { ticks: { color: '#999' }, grid: { color: '#eee' } },
      x: { ticks: { color: '#999' }, grid: { color: '#eee' }, maxRotation: 0, minRotation: 0 }, // Prevent x-axis labels from rotating
    },
  };

  const doughnutData = {
    labels: ['Desktop', 'Tablet', 'Phone'],
    datasets: [
      {
        data: [65, 15, 20],
        backgroundColor: ['#6366F1', '#F59E42', '#10B981'],
        borderWidth: 0,
      },
    ],
  };

  const doughnutOptions = {
    responsive: true,
    maintainAspectRatio: false, // Ensure the doughnut chart fits within its container
    plugins: {
      legend: { display: false },
      tooltip: { enabled: true },
    },
  };

  const barChartData = {
    labels: ['Product A', 'Product B', 'Product C', 'Product D'],
    datasets: [
      {
        label: 'Sales',
        data: [5000, 10000, 7500, 12000],
        backgroundColor: ['#6366F1', '#F59E42', '#10B981', '#A78BFA'],
      },
    ],
  };

  const barChartOptions = {
    responsive: true,
    maintainAspectRatio: false,
    plugins: {
      legend: { display: false },
      title: { display: true, text: 'Product Sales' },
    },
    scales: {
      y: { ticks: { color: '#999' }, grid: { color: '#eee' } },
      x: { ticks: { color: '#999' }, grid: { color: '#eee' } },
    },
  };

  const pieChartData = {
    labels: ['North', 'South', 'East', 'West'],
    datasets: [
      {
        data: [25, 35, 20, 20],
        backgroundColor: ['#6366F1', '#F59E42', '#10B981', '#A78BFA'],
        borderWidth: 0,
      },
    ],
  };

  const pieChartOptions = {
    responsive: true,
    maintainAspectRatio: false,
    plugins: {
      legend: { position: 'bottom' as const }, // Use 'as const' to ensure the type matches the expected values
      tooltip: { enabled: true },
    },
  };

  // Card data
  const cards = [
    {
      title: 'BUDGET',
      value: '$24k',
      info: '12% ↑ Since last month',
      color: '#6366F1',
    },
    {
      title: 'TOTAL CUSTOMERS',
      value: '1.6k',
      info: '16% ↓ Since last month',
      color: '#10B981',
    },
    {
      title: 'TASK PROGRESS',
      value: '75.5%',
      info: '',
      color: '#F59E42',
    },
    {
      title: 'TOTAL PROFIT',
      value: '$15k',
      info: '',
      color: '#A78BFA',
    },
  ];

  const getCardIcon = (title: string) => {
    switch (title) {
      case 'BUDGET':
        return <AttachMoney sx={{ color: '#6366F1', fontSize: 30 }} />;
      case 'TOTAL CUSTOMERS':
        return <People sx={{ color: '#10B981', fontSize: 30 }} />;
      case 'TASK PROGRESS':
        return <Task sx={{ color: '#F59E42', fontSize: 30 }} />;
      case 'TOTAL PROFIT':
        return <TrendingUp sx={{ color: '#A78BFA', fontSize: 30 }} />;
      default:
        return null;
    }
  };

  return (
    <Box sx={{ width: '100%' }}>
      <Grid container spacing={3}>
        {/* Top four statistic cards */}
        {cards.map((card) => (
          <Grid item xs={12} sm={6} md={3} key={card.title}>
            <Box
              sx={{
                backgroundColor: '#fff',
                borderRadius: 0,
                boxShadow: 2,
                p: 3,
                height: 130, // Ensure consistent height
                display: 'flex',
                flexDirection: 'column',
                justifyContent: 'center', // Vertically center content
                alignItems: 'flex-start',
              }}
            >
              <Box sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
                {getCardIcon(card.title)} {/* Render the icon */}
                <Typography
                  sx={{
                    color: '#999',
                    fontWeight: 500,
                    fontSize: 13,
                    letterSpacing: 1,
                  }}
                >
                  {card.title}
                </Typography>
              </Box>
              <Typography
                variant="h5"
                sx={{ color: card.color, fontWeight: 700 }}
              >
                {card.value}
              </Typography>
              {card.title === 'TASK PROGRESS' && (
                <Box sx={{ width: '100%', mt: 1 }}>
                  <LinearProgress
                    variant="determinate"
                    value={parseFloat(card.value)}
                    sx={{
                      height: 8,
                      borderRadius: 5,
                      backgroundColor: '#f0f0f0',
                      '& .MuiLinearProgress-bar': {
                        backgroundColor: card.color,
                      },
                    }}
                  />
                </Box>
              )}
              {card.info && (
                <Box
                  sx={{
                    display: 'flex',
                    alignItems: 'center',
                    gap: 0.5, // Add spacing between the elements
                  }}
                >
                  <Box
                    component="span"
                    sx={{
                      display: 'flex',
                      alignItems: 'center', // Vertically center content
                      justifyContent: 'center', // Horizontally center content
                      color: card.info.indexOf('↓') >= 0 ? '#EF4444' : '#10B981', // Red for negative, green for positive
                      fontWeight: 700,
                      fontSize: 13, // Ensure consistent font size
                      lineHeight: '20.8px', // Match the taller height
                      marginRight: 0.5,
                    }}
                  >
                    {card.info.indexOf('↓') >= 0 ? (
                      <ArrowDownward fontSize="small" />
                    ) : (
                      <ArrowUpward fontSize="small" />
                    )}
                    {card.info.split(' ')[0]} {/* Extract percentage */}
                  </Box>
                  <Typography
                    component="span"
                    sx={{
                      fontSize: 13, // Ensure consistent font size
                      lineHeight: '20.8px', // Match the taller height
                      color: '#000', // Fixed black color for "Since last month"
                    }}
                  >
                    {card.info.split(' ').slice(2).join(' ')} {/* Keep "Since last month" black */}
                  </Typography>
                </Box>
              )}
            </Box>
          </Grid>
        ))}
        {/* Left bottom chart card */}
        <Grid item xs={12} md={8}>
          <Box
            sx={{
              backgroundColor: '#fff',
              borderRadius: 0,
              boxShadow: 2,
              p: 3,
              height: '100%', // Match height with the right card
              display: 'flex',
              flexDirection: 'column',
              justifyContent: 'center', // Vertically center content
            }}
          >
            <Typography
              variant="h6"
              sx={{ mb: 2, color: '#181818', fontWeight: 700 }}
            >
              Sales
            </Typography>
            <Box sx={{ position: 'relative', height: 'auto' }}>
              <Line data={lineChartData} options={lineChartOptions} />
            </Box>
          </Box>
        </Grid>
        {/* Right bottom doughnut chart card */}
        <Grid item xs={12} md={4}>
          <Box
            sx={{
              backgroundColor: '#fff',
              borderRadius: 0,
              boxShadow: 2,
              p: 3,
              height: '100%', // Match height with the left card
              display: 'flex',
              flexDirection: 'column',
              alignItems: 'center',
              justifyContent: 'center', // Vertically center content
            }}
          >
            <Typography
              variant="h6"
              sx={{ mb: 2, color: '#181818', fontWeight: 700 }}
            >
              Traffic Source
            </Typography>
            <Box sx={{ height: '200px', width: '200px', position: 'relative' }}>
              <Doughnut data={doughnutData} options={doughnutOptions} />
            </Box>
            <Box
              sx={{
                display: 'flex',
                justifyContent: 'space-around',
                width: '100%',
                mt: 2,
              }}
            >
              <Box sx={{ textAlign: 'center' }}>
                <Typography variant="caption">Desktop</Typography>
              </Box>
              <Box sx={{ textAlign: 'center' }}>
                <Typography variant="caption">Tablet</Typography>
              </Box>
              <Box sx={{ textAlign: 'center' }}>
                <Typography variant="caption">Phone</Typography>
              </Box>
            </Box>
          </Box>
        </Grid>
        {/* Additional Bar Chart */}
        <Grid item xs={12} md={6}>
          <Box
            sx={{
              backgroundColor: '#fff',
              borderRadius: 0,
              boxShadow: 2,
              p: 3,
              minHeight: 320,
              display: 'flex',
              flexDirection: 'column',
              justifyContent: 'center',
            }}
          >
            <Typography
              variant="h6"
              sx={{ mb: 2, color: '#181818', fontWeight: 700 }}
            >
              Product Sales
            </Typography>
            <Box sx={{ position: 'relative', height: '100%' }}>
              <Bar data={barChartData} options={barChartOptions} />
            </Box>
          </Box>
        </Grid>
        {/* Additional Pie Chart */}
        <Grid item xs={12} md={6}>
          <Box
            sx={{
              backgroundColor: '#fff',
              borderRadius: 0,
              boxShadow: 2,
              p: 3,
              minHeight: 320,
              display: 'flex',
              flexDirection: 'column',
              alignItems: 'center',
              justifyContent: 'center',
            }}
          >
            <Typography
              variant="h6"
              sx={{ mb: 2, color: '#181818', fontWeight: 700 }}
            >
              Regional Distribution
            </Typography>
            <Box sx={{ height: '200px', width: '200px', position: 'relative' }}>
              <Pie data={pieChartData} options={pieChartOptions} />
            </Box>
          </Box>
        </Grid>
      </Grid>
    </Box>
  );
};

export default StatisticsTab;
